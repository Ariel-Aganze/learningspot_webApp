"""accounts.views: dashboards views."""
from django.urls import reverse
from ..models import OrganizationEnrollment
from ._common import (  # noqa: F401
    Assignment,
    AssignmentSubmission,
    Count,
    Course,
    CourseApproval,
    CourseMaterial,
    CoursePeriod,
    CourseProgress,
    EmptyPage,
    Event,
    Organization,
    PageNotAnInteger,
    Paginator,
    PaymentProof,
    Q,
    Question,
    Quiz,
    QuizAnswer,
    QuizAttempt,
    StudentCourseAssignment,
    StudentProfile,
    Timesheet,
    User,
    is_admin,
    is_teacher,
    json,
    login_required,
    messages,
    redirect,
    render,
    timedelta,
    timezone,
    user_passes_test,
)

@login_required
def student_dashboard(request):
    """
    Enhanced student dashboard that handles both organization and regular students
    """
    from django.utils import timezone
    from courses.models import CourseProgress
    
    # FIXED: Allow admin users to access student dashboard when redirected
    # Only restrict access to users who are neither students nor admins
    if request.user.user_type != 'student' and not (request.user.is_staff or request.user.is_superuser):
        messages.error(request, "Access denied. This page is for students only.")
        return redirect('login')
    
    # If admin is accessing this page, redirect them to their proper dashboard
    if request.user.is_staff or request.user.is_superuser:
        return redirect('admin_dashboard')
    
    # Get or create student profile
    try:
        student_profile = StudentProfile.objects.get(user=request.user)
    except StudentProfile.DoesNotExist:
        student_profile = StudentProfile.objects.create(user=request.user)
    
    # Initialize variables
    all_courses = []
    total_courses = 0
    active_courses = 0
    completed_courses = 0
    avg_progress = 0
    has_pending_placement_test = False
    
    # Get course periods for this student
    course_periods = CoursePeriod.objects.filter(student=request.user)
    
    # Create a dictionary to map courses to their periods
    course_period_dict = {period.course_id: period for period in course_periods}
    
    # Get courses ending soon (within 3 days)
    ending_soon_periods = [period for period in course_periods if period.is_ending_soon()]
    
    # Method 1: Handle Organization Students
    if hasattr(student_profile, 'organization') and student_profile.organization:
        try:
            from ..models import StudentCourseAssignment
            
            # Get assigned courses through organization
            course_assignments = StudentCourseAssignment.objects.filter(
                student=request.user,
                organization=student_profile.organization,
                is_active=True
            ).select_related('course')
            
            for assignment in course_assignments:
                course = assignment.course
                
                # Get course progress
                progress = CourseProgress.objects.filter(
                    user=request.user,
                    course=course
                ).first()
                
                # Get course period if it exists
                course_period = course_period_dict.get(course.id)
                
                # PRESERVE YOUR LOGIC: Organization students skip placement test
                # Check for placement tests - but organization students should skip them
                placement_test = course.get_placement_test()
                
                has_placement_test = bool(placement_test)
                
                # IMPORTANT: Organization students should NOT need placement test
                # But keep your existing logic for now to avoid breaking things
                if (has_placement_test and 
                    not student_profile.proficiency_level):
                    # Only consider courses that are within their access period or don't have a period set
                    if not course_period or (course_period and course_period.is_active()):
                        # MODIFIED: Don't set has_pending_placement_test for org students
                        # Organization students should bypass placement test entirely
                        pass  # has_pending_placement_test remains False for org students
                
                # Check access status - organization students typically have free access
                can_access = student_profile.has_free_access if hasattr(student_profile, 'has_free_access') else True
                access_expired = False
                if can_access and course_period:
                    access_expired = course_period.is_expired()
                    can_access = can_access and not access_expired
                
                course_data = {
                    'course': course,
                    'access_type': 'organization',
                    'assignment': assignment,
                    'payment': None,
                    'course_period': course_period,
                    'progress': progress,
                    'can_access': can_access,
                    'access_expired': access_expired,
                    'has_placement_test': False,  # FIXED: Org students don't need placement test
                    'placement_test': None,  # FIXED: No placement test for org students
                }
                all_courses.append(course_data)
                
                # Update counters
                total_courses += 1
                if can_access:
                    active_courses += 1
                if progress and progress.status == 'completed':
                    completed_courses += 1
                    
        except ImportError:
            # Organization models not available, fall back to payment method
            pass
    
    # Method 2: Handle Regular Students (Payment-based)
    payment_proofs = PaymentProof.objects.filter(user=request.user)
    
    for payment in payment_proofs:
        course = payment.course
        
        # Skip if already added as organization course
        if any(cd['course'].id == course.id for cd in all_courses):
            continue
        
        # Get course progress
        try:
            progress = CourseProgress.objects.filter(
                user=request.user,
                course=payment.course
            ).first()
            payment.progress = progress
        except:
            payment.progress = None
        
        # Add course period if it exists
        course_period = course_period_dict.get(payment.course.id)
        
        # Check for placement tests - ONLY for regular students, and only
        # for courses set up to use one
        placement_test = course.get_placement_test()
        
        has_placement_test = bool(placement_test)
        if (has_placement_test and 
            payment.status == 'approved' and 
            not student_profile.proficiency_level):
            # Only consider courses that are within their access period or don't have a period set
            if not course_period or (course_period and course_period.is_active()):
                has_pending_placement_test = True
        
        # Check access status
        can_access = payment.status == 'approved'
        access_expired = False
        if can_access and course_period:
            access_expired = course_period.is_expired()
            can_access = can_access and not access_expired
        
        course_data = {
            'course': course,
            'access_type': 'payment',
            'assignment': None,
            'payment': payment,
            'course_period': course_period,
            'progress': payment.progress,
            'can_access': can_access,
            'access_expired': access_expired,
            'has_placement_test': has_placement_test,
            'placement_test': placement_test,
        }
        all_courses.append(course_data)
        
        # Update counters
        total_courses += 1
        if can_access:
            active_courses += 1
        if payment.progress and payment.progress.status == 'completed':
            completed_courses += 1
    
    # Calculate average progress
    if all_courses:
        total_progress = 0
        courses_with_progress = 0
        for course_data in all_courses:
            if course_data['progress'] and course_data['can_access']:
                total_progress += course_data['progress'].progress_percentage
                courses_with_progress += 1
        
        if courses_with_progress > 0:
            avg_progress = int(total_progress / courses_with_progress)
    
    # Get upcoming events (if events app is available)
    upcoming_events = []
    try:
        from events.models import Event
        upcoming_events = Event.objects.filter(
            students=request.user,
            start_datetime__gte=timezone.now()
        ).order_by('start_datetime')[:5]
    except ImportError:
        pass
    
    context = {
        'assistant_inline': True,
        **_student_dashboard_extras(request.user, student_profile, all_courses),
        'student_profile': student_profile,
        'all_courses': all_courses,
        'total_courses': total_courses,
        'active_courses': active_courses,
        'completed_courses': completed_courses,
        'avg_progress': avg_progress,
        'has_pending_placement_test': has_pending_placement_test,
        'course_periods': course_periods,
        'ending_soon_periods': ending_soon_periods,
        'upcoming_events': upcoming_events,
        
        # Legacy support for existing templates that might still reference these
        'payment_proofs': payment_proofs if not (hasattr(student_profile, 'organization') and student_profile.organization) else [],
    }
    
    return render(request, 'accounts/student_dashboard.html', context)

def _student_dashboard_extras(user, student_profile, all_courses):
    """Presentation data for the student dashboard: course cards, week, to-dos, grades."""
    from datetime import timedelta
    from django.utils import timezone
    from courses import selfpaced
    from courses.models import Assignment, AssignmentSubmission, LessonProgress
    from events.models import Event
    from ..teaching import teacher_for

    now = timezone.now()
    today = timezone.localdate()
    todo = []

    for data in all_courses:
        course = data['course']
        data['teacher'] = None if course.is_self_paced else teacher_for(user, course)
        data['percent'] = data['progress'].progress_percentage if data['progress'] else 0
        data['next_lesson'] = None
        if course.is_self_paced:
            progress = selfpaced.progress_for(user, course)
            data['percent'] = progress['percent']
            data['lessons'] = progress
            if data['can_access'] and progress['total'] and not progress['finished']:
                data['next_lesson'] = progress['next_lesson']
                todo.append({'icon': 'bi-play-btn', 'tone': 'green', 'title': progress['next_lesson'].title,
                             'meta': f"{course.title} · lesson {progress['done'] + 1} of {progress['total']}",
                             'when': 'Continue', 'url': reverse('lesson_view', args=[course.slug, progress['next_lesson'].id]),
                             'action': 'Resume', 'sort': now})
        if data['can_access'] and data['has_placement_test'] and not student_profile.proficiency_level:
            todo.append({'icon': 'bi-clipboard-check', 'tone': 'warn', 'title': 'Placement test',
                         'meta': f"{course.title} · {data['placement_test'].time_limit or 30} minutes",
                         'when': 'To do', 'url': reverse('take_placement_test', args=[course.id]),
                         'action': 'Start', 'sort': now - timedelta(days=1)})

    open_ids = [d['course'].id for d in all_courses if d['can_access']]
    submitted = set(AssignmentSubmission.objects.filter(student=user).values_list('assignment_id', flat=True))
    for a in (Assignment.objects.filter(course_id__in=open_ids, status='published', due_date__gte=now)
              .exclude(id__in=submitted).select_related('course').order_by('due_date')[:4]):
        days = (timezone.localtime(a.due_date).date() - today).days
        todo.append({'icon': 'bi-journal-text', 'tone': 'purple', 'title': a.title,
                     'meta': f"{a.course.title} · {a.points} points",
                     'when': 'Due today' if days == 0 else 'Due tomorrow' if days == 1 else f"Due {timezone.localtime(a.due_date):%b %d}",
                     'url': reverse('assignment_detail', args=[a.id]), 'action': 'Open', 'sort': a.due_date})
    todo.sort(key=lambda item: item['sort'])

    # This week (Monday to Sunday) and the classes to come.
    monday = today - timedelta(days=today.weekday())
    events = list(Event.objects.filter(students=user, start_datetime__date__gte=monday,
                                       start_datetime__date__lt=monday + timedelta(days=21))
                  .select_related('teacher').order_by('start_datetime'))
    per_day = {}
    for event in events:
        per_day.setdefault(timezone.localtime(event.start_datetime).date(), []).append(event)
    week = [{'date': monday + timedelta(days=i), 'is_today': monday + timedelta(days=i) == today,
             'count': len(per_day.get(monday + timedelta(days=i), []))} for i in range(7)]
    coming = [e for e in events if e.end_datetime >= now][:8]
    week_end = monday + timedelta(days=7)
    classes_this_week = sum(1 for e in events if e.end_datetime >= now and timezone.localtime(e.start_datetime).date() < week_end)

    graded = list(AssignmentSubmission.objects.filter(student=user, grade__isnull=False)
                  .select_related('assignment', 'assignment__course').order_by('-graded_at', '-submitted_at'))
    scores = [100 * s.grade / s.assignment.points for s in graded if s.assignment.points]
    recent = [{'icon': 'bi-check2-circle', 'title': p.lesson.title, 'meta': p.lesson.module.course.title,
               'at': p.completed_at, 'url': reverse('lesson_view', args=[p.lesson.module.course.slug, p.lesson_id]),
               'label': 'Review'}
              for p in LessonProgress.objects.filter(student=user).select_related('lesson__module__course').order_by('-completed_at')[:4]]
    recent += [{'icon': 'bi-award', 'title': s.assignment.title, 'meta': f"{s.assignment.course.title} · {s.grade}/{s.assignment.points}",
                'at': s.graded_at or s.submitted_at, 'url': reverse('assignment_detail', args=[s.assignment_id]), 'label': 'View'}
               for s in graded[:4]]
    recent.sort(key=lambda item: item['at'], reverse=True)

    return {
        'todo': todo[:6],
        'assignments_due': sum(1 for item in todo if item['icon'] == 'bi-journal-text'),
        'week': week,
        'week_label': monday.strftime('%B %Y'),
        'coming_events': coming,
        'classes_this_week': classes_this_week,
        'recent_activity': recent[:5],
        'avg_grade': round(sum(scores) / len(scores)) if scores else None,
        'graded_count': len(scores),
    }


def _teacher_dashboard_extras(teacher, assigned_students):
    """Presentation data for the teacher dashboard: courses, week, grading."""
    from courses.models import Assignment, AssignmentSubmission, CourseMaterial
    from ..models import PaymentProof, TeacherAssignment
    from ..teaching import courses_taught

    now = timezone.now()
    today = timezone.localdate()
    student_ids = [p.user_id for p in assigned_students]
    rows = list(TeacherAssignment.objects.filter(teacher=teacher))
    general = [r.student_id for r in rows if not r.course_id]
    approved = {}
    for course_id, user_id in PaymentProof.objects.filter(user_id__in=general, status='approved').values_list('course_id', 'user_id'):
        approved.setdefault(course_id, set()).add(user_id)

    courses = list(courses_taught(teacher))
    for course in courses:
        course.student_total = len({r.student_id for r in rows if r.course_id == course.id} | approved.get(course.id, set()))
        course.material_total = CourseMaterial.objects.filter(course=course).count()
        course.assignment_total = Assignment.objects.filter(course=course).count()
        course.to_grade = AssignmentSubmission.objects.filter(
            assignment__course=course, student_id__in=student_ids, status__in=['submitted', 'late']).count()

    to_grade = list(AssignmentSubmission.objects.filter(
        assignment__course__in=courses, student_id__in=student_ids, status__in=['submitted', 'late'])
        .select_related('student', 'assignment', 'assignment__course').order_by('submitted_at')[:6])
    to_grade_total = sum(c.to_grade for c in courses)

    monday = today - timedelta(days=today.weekday())
    events = list(Event.objects.filter(teacher=teacher, start_datetime__date__gte=monday,
                                       start_datetime__date__lt=monday + timedelta(days=21))
                  .prefetch_related('students').order_by('start_datetime'))
    per_day = {}
    for event in events:
        per_day.setdefault(timezone.localtime(event.start_datetime).date(), []).append(event)
    week = [{'date': monday + timedelta(days=i), 'is_today': monday + timedelta(days=i) == today,
             'count': len(per_day.get(monday + timedelta(days=i), []))} for i in range(7)]
    coming = [e for e in events if e.end_datetime >= now][:8]
    week_end = monday + timedelta(days=7)
    return {
        'my_courses': courses,
        'to_grade': to_grade,
        'to_grade_total': to_grade_total,
        'week': week,
        'week_label': monday.strftime('%B %Y'),
        'coming_events': coming,
        'classes_this_week': sum(1 for e in events if e.end_datetime >= now and timezone.localtime(e.start_datetime).date() < week_end),
    }


@login_required
@user_passes_test(is_teacher)
def teacher_dashboard(request):
    """
    Teacher dashboard view with data for confirmed timesheets and course materials
    """
    
    
    # Initialize variables
    assigned_students = []
    events = []
    recent_quizzes = []
    recent_attempts = []
    confirmed_timesheets = []
    course_materials = []
    teacher_courses = []
    recent_submissions = []
    assignments = []
    error_message = None
    debug_info = {}
    
    try:
        # Get assigned students
        from ..models import TeacherAssignment
        my_rows = list(TeacherAssignment.objects.filter(teacher=request.user).select_related('course'))
        courses_by_student = {}
        for row in my_rows:
            if row.course_id:
                courses_by_student.setdefault(row.student_id, []).append(row.course)
        assigned_students = list(
            StudentProfile.objects.filter(user_id__in={row.student_id for row in my_rows})
            .select_related('user').order_by('user__first_name', 'user__last_name')
        )
        for profile in assigned_students:
            profile.teaching_courses = courses_by_student.get(profile.user_id, [])
        debug_info['assigned_student_count'] = len(assigned_students)
        
        # Get confirmed timesheets
        confirmed_timesheets = Timesheet.objects.filter(
            teacher=request.user,
            status='confirmed'
        ).select_related('student').prefetch_related('time_options')
        debug_info['confirmed_timesheet_count'] = confirmed_timesheets.count()
        
        # Get upcoming events
        today = timezone.now()
        events = Event.objects.filter(
            teacher=request.user,
            end_datetime__gte=today
        ).order_by('start_datetime')[:5]
        debug_info['upcoming_event_count'] = events.count()
        
        # Get student IDs
        student_ids = [profile.user_id for profile in assigned_students]
        debug_info['student_ids'] = student_ids
        
        courses = Course.objects.none()
        course_ids = set()
        
        # Only process data if there are assigned students
        if student_ids:
            # The courses this teacher teaches (per-course assignments). Students
            # with only a general link bring in the courses they paid for.
            course_ids.update(row.course_id for row in my_rows if row.course_id)
            general_ids = [row.student_id for row in my_rows if not row.course_id]
            if general_ids:
                course_ids.update(PaymentProof.objects.filter(
                    user_id__in=general_ids, status='approved').values_list('course_id', flat=True))
            
            # Get all relevant courses
            courses = Course.objects.filter(id__in=course_ids)
            debug_info['course_ids'] = list(course_ids)
            debug_info['course_count'] = courses.count()
            
            # Get teacher's courses for the course materials section
            teacher_courses = courses
            
            # Get course materials for courses taught by this teacher
            course_materials = CourseMaterial.objects.filter(
                course__in=courses
            ).select_related('course').order_by('-id')[:5]
            debug_info['course_materials_count'] = course_materials.count()
            
            # Get assignments for these courses
            assignments = Assignment.objects.filter(
                course__in=courses
            ).order_by('-created_at')[:5]
            
            # Get submission counts for each assignment
            for assignment in assignments:
                assignment.submission_count = assignment.submissions.count()
                assignment.ungraded_count = assignment.submissions.filter(status='submitted').count()
            
            # Get recent quiz information
            if courses.exists():
                recent_quizzes = Quiz.objects.filter(
                    course__in=courses,
                    is_active=True
                ).select_related('course').order_by('-created_at')[:5]
                debug_info['recent_quiz_count'] = recent_quizzes.count()
            
            # Get recent quiz attempts
            recent_attempts = QuizAttempt.objects.filter(
                student_id__in=student_ids,
                status__in=['completed', 'timed_out']
            ).select_related('student', 'quiz').order_by('-end_time')[:10]
            debug_info['recent_attempt_count'] = recent_attempts.count()
            
            # Add pending grading flag to each attempt
            for attempt in recent_attempts:
                # Check if this attempt has any answers that need manual grading
                pending_grading = QuizAnswer.objects.filter(
                    quiz_attempt=attempt
                ).filter(
                    Q(text_answer__isnull=False) | 
                    Q(file_answer__isnull=False) | 
                    Q(voice_answer__isnull=False)  # Updated field name from voice_recording to voice_answer
                ).exists()
                attempt.has_pending_grading = pending_grading
            
            # Get recent assignment submissions
            recent_submissions = AssignmentSubmission.objects.filter(
                assignment__course__in=courses,
                student_id__in=student_ids
            ).select_related('student', 'assignment').order_by('-submitted_at')[:5]
    
        # Calculate quiz and question statistics
        quiz_stats, question_stats = calculate_quiz_stats(student_ids, courses)
        debug_info['quiz_stats'] = quiz_stats
        debug_info['question_stats'] = question_stats
        
    except Exception as e:
        import traceback
        error_message = f"An error occurred while loading the dashboard: {str(e)}"
        debug_info['error'] = str(e)
        debug_info['traceback'] = traceback.format_exc()
    
    # Prepare context with all data
    context = {
        'assigned_students': assigned_students,
        'confirmed_timesheets': confirmed_timesheets,
        'events': events,
        'recent_quizzes': recent_quizzes,
        'recent_attempts': recent_attempts,
        'question_stats': question_stats if 'question_stats' in locals() else {'total': 0, 'multiple_choice': 0, 'other': 0},
        'quiz_stats': quiz_stats if 'quiz_stats' in locals() else {'total_quizzes': 0, 'total_attempts': 0, 'avg_score': 0, 'pass_rate': 0},
        'error_message': error_message,
        'debug_info': json.dumps(debug_info, indent=2) if request.user.is_staff else None,
        'course_materials': course_materials,
        'teacher_courses': teacher_courses,
        'recent_submissions': recent_submissions,
        'assignments': assignments,
        **_teacher_dashboard_extras(request.user, assigned_students),
    }
    
    return render(request, 'accounts/teacher_dashboard.html', context)

@login_required
@user_passes_test(is_admin)
def admin_dashboard(request):
    from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
    from django.db.models import Count, Q, Sum
    from courses.models import Course, CourseMaterial, Assignment, PaymentSettings
    from datetime import datetime, timedelta
    
    # Get all data with proper ordering
    pending_payments = PaymentProof.objects.filter(status='pending').order_by('-submitted_at')
    students = User.objects.filter(user_type='student').prefetch_related('teacher_assignments__teacher', 'teacher_assignments__course').order_by('-date_joined')
    teachers = User.objects.filter(user_type='teacher').order_by('-date_joined')
    
    # Updated to use Organization model
    organizations = Organization.objects.all().order_by('-created_at')
    
    # Get assignments data with submission counts
    assignments = Assignment.objects.all().order_by('-created_at')
    for assignment in assignments:
        assignment.submission_count = assignment.submissions.count()
        assignment.ungraded_count = assignment.submissions.filter(status='submitted').count()
    
    # Get materials data
    materials = CourseMaterial.objects.all().order_by('course__title', 'order')
    
    # Get course data for course management tab
    all_courses = Course.objects.all().order_by('-created_at')
    
    # Add enrolled count for each course
    for course in all_courses:
        course.enrolled_count = PaymentProof.objects.filter(
            course=course,
            status='approved'
        ).count()
    
    # Course statistics
    active_courses_count = all_courses.filter(is_active=True).count()
    inactive_courses_count = all_courses.filter(is_active=False).count()
    total_enrollments = PaymentProof.objects.filter(status='approved').count()
    
    # Get payment settings
    payment_settings = PaymentSettings.get_settings()
    
    # Get approved payment proofs for each student
    for student in students:
        # Add approved courses to each student object for display in the template
        student.approved_courses = PaymentProof.objects.filter(
            user=student,
            status='approved'
        ).select_related('course')
    
    # User Management Statistics for the user management tab
    total_users = User.objects.count()
    active_users = User.objects.filter(is_active=True).count()
    students_count = User.objects.filter(user_type='student').count()
    teachers_count = User.objects.filter(user_type='teacher').count()
    admins_count = User.objects.filter(user_type='admin').count()
    
    # Get recent users for the user management preview (last 10 users)
    recent_users = User.objects.all().order_by('-date_joined')[:10]
    
    # ========== SUBSCRIPTION MANAGEMENT DATA ==========
    
    # Get current date for calculations
    today = timezone.now().date()
    
    # All course periods (subscriptions)
    all_subscriptions = CoursePeriod.objects.all().select_related('student', 'course').order_by('-created_at')
    
    # Active subscriptions (currently valid)
    active_subscriptions = CoursePeriod.objects.filter(
        start_date__lte=today,
        end_date__gte=today
    ).select_related('student', 'course')
    
    # Expired subscriptions
    expired_subscriptions = CoursePeriod.objects.filter(
        end_date__lt=today
    ).select_related('student', 'course')
    
    # Subscriptions expiring soon (within 7 days)
    expiring_soon_date = today + timedelta(days=7)
    expiring_soon_subscriptions = CoursePeriod.objects.filter(
        end_date__gte=today,
        end_date__lte=expiring_soon_date
    ).select_related('student', 'course')
    
    # Subscription statistics
    total_subscriptions = all_subscriptions.count()
    active_subscriptions_count = active_subscriptions.count()
    expired_subscriptions_count = expired_subscriptions.count()
    expiring_soon_count = expiring_soon_subscriptions.count()
    
    # Monthly revenue calculation (approximate based on course prices)
    monthly_revenue = 0
    for subscription in active_subscriptions:
        try:
            # Price for the student's level (or the single price for
            # programs without levels)
            profile = getattr(subscription.student, 'student_profile', None)
            proficiency_level = profile.proficiency_level if profile else None
            price = subscription.course.get_level_price(proficiency_level)
            if price:
                monthly_revenue += float(price)
        except:
            continue
    
    # Subscription trends (last 30 days)
    thirty_days_ago = today - timedelta(days=30)
    new_subscriptions_30_days = CoursePeriod.objects.filter(
        created_at__gte=thirty_days_ago
    ).count()
    
    # Students with multiple subscriptions
    students_with_multiple_subs = CoursePeriod.objects.values('student').annotate(
        subscription_count=Count('id')
    ).filter(subscription_count__gt=1)
    
    # Organization subscription statistics
    org_active_subscriptions = 0
    org_total_students = 0
    for org in organizations:
        if org.is_subscription_active:
            org_active_subscriptions += 1
            org_total_students += org.get_active_students_count()
    
    # Recent subscription activities (last 10)
    recent_subscription_activities = CoursePeriod.objects.all().order_by('-updated_at')[:10]
    
    # Add calculated fields to subscriptions for template display
    for subscription in all_subscriptions:
        subscription.is_active = subscription.is_active()
        subscription.is_expired = subscription.is_expired()
        subscription.is_expiring_soon = subscription.is_ending_soon(days=7)
        subscription.days_remaining = subscription.days_remaining()
        
        # Get student's current proficiency level and price
        if hasattr(subscription.student, 'student_profile'):
            profile = subscription.student.student_profile
            subscription.proficiency_level = profile.proficiency_level
            subscription.monthly_price = subscription.course.get_level_price(profile.proficiency_level) or 0
        else:
            subscription.proficiency_level = None
            subscription.monthly_price = subscription.course.get_level_price(None) or 0
    
    # Students without active subscriptions but with payment proofs
    students_needing_subscriptions = User.objects.filter(
        user_type='student',
        payment_proofs__status='approved'
    ).exclude(
        course_periods__start_date__lte=today,
        course_periods__end_date__gte=today
    ).distinct()
    
    # ========== END SUBSCRIPTION DATA ==========
    
    # Pagination - 5 items per page for each tab
    paginator_payments = Paginator(pending_payments, 5)
    paginator_students = Paginator(students, 5)
    paginator_teachers = Paginator(teachers, 5)
    paginator_organizations = Paginator(organizations, 5)
    paginator_assignments = Paginator(assignments, 5)
    paginator_materials = Paginator(materials, 5)
    paginator_courses = Paginator(all_courses, 10)
    paginator_subscriptions = Paginator(all_subscriptions, 10)
    paginator_expiring_subscriptions = Paginator(expiring_soon_subscriptions, 5)
    
    # Get page numbers from request with correct parameter names
    page_payments = request.GET.get('pending_page', 1)
    page_students = request.GET.get('students_page', 1)
    page_teachers = request.GET.get('teachers_page', 1)
    page_organizations = request.GET.get('organizations_page', 1)
    page_assignments = request.GET.get('assignments_page', 1)
    page_materials = request.GET.get('materials_page', 1)
    page_courses = request.GET.get('courses_page', 1)
    page_subscriptions = request.GET.get('subscriptions_page', 1)
    page_expiring = request.GET.get('expiring_page', 1)
    
    # Get the paginated data with error handling
    def get_paginated_page(paginator, page_num):
        try:
            return paginator.page(page_num)
        except PageNotAnInteger:
            return paginator.page(1)
        except EmptyPage:
            return paginator.page(paginator.num_pages)
    
    pending_payments_page = get_paginated_page(paginator_payments, page_payments)
    students_page = get_paginated_page(paginator_students, page_students)
    teachers_page = get_paginated_page(paginator_teachers, page_teachers)
    organizations_page = get_paginated_page(paginator_organizations, page_organizations)
    assignments_page = get_paginated_page(paginator_assignments, page_assignments)
    materials_page = get_paginated_page(paginator_materials, page_materials)
    courses_page = get_paginated_page(paginator_courses, page_courses)
    subscriptions_page = get_paginated_page(paginator_subscriptions, page_subscriptions)
    expiring_subscriptions_page = get_paginated_page(paginator_expiring_subscriptions, page_expiring)
    
    # Overview: sign-ups per week, things waiting, the subscription tab's numbers
    from subscriptions.models import MonthlyPayment, MonthlySubscription
    from ..models import TeacherAssignment
    today = timezone.localdate()
    monday = today - timedelta(days=today.weekday())
    weeks = []
    for i in range(7, -1, -1):
        start = monday - timedelta(weeks=i)
        weeks.append({'start': start, 'count': User.objects.filter(
            user_type='student', date_joined__date__gte=start, date_joined__date__lt=start + timedelta(days=7)).count()})
    peak = max([w['count'] for w in weeks] + [1])
    for w in weeks:
        w['height'] = max(4, round(100 * w['count'] / peak)) if w['count'] else 4
    pending_monthly = MonthlyPayment.objects.filter(status='pending').count()
    overview = {
        'signup_weeks': weeks,
        'signups_8_weeks': sum(w['count'] for w in weeks),
        'new_students_week': weeks[-1]['count'],
        'students_without_teacher': User.objects.filter(user_type='student', is_active=True)
            .exclude(id__in=TeacherAssignment.objects.values('student_id')).count(),
        'pending_monthly_payments': pending_monthly,
        'recent_students': User.objects.filter(user_type='student').order_by('-date_joined')[:6],
        'subscription_stats': {
            'total_subscriptions': MonthlySubscription.objects.count(),
            'active_subscriptions': MonthlySubscription.objects.filter(status='active').count(),
            'pending_payments': pending_monthly,
            'monthly_revenue': MonthlyPayment.objects.filter(
                status='verified', payment_month__year=today.year, payment_month__month=today.month,
            ).aggregate(total=Sum('amount_paid'))['total'] or 0,
            'suspended_subscriptions': MonthlySubscription.objects.filter(status='suspended').count(),
        },
        'recent_subscription_payments': MonthlyPayment.objects.select_related(
            'subscription__course', 'subscription__student').order_by('-id')[:8],
    }

    # Context with paginated data and all management data
    context = {
        **overview,
        # Existing paginated data
        'pending_payments': pending_payments_page,
        'students': students_page,
        'teachers': teachers_page,
        'organizations': organizations_page,
        'assignments': assignments_page,
        'materials': materials_page,
        'now': timezone.now(),
        'new_since': timezone.now() - timedelta(days=7),
        'pending_org_enrollments': list(
            OrganizationEnrollment.objects.filter(status='pending').select_related('course')
        ),
        
        # User Management Data
        'total_users': total_users,
        'active_users': active_users,
        'students_count': students_count,
        'teachers_count': teachers_count,
        'admins_count': admins_count,
        'recent_users': recent_users,
        
        # Course Management Data
        'all_courses': courses_page,
        'all_courses_unpaginated': all_courses,
        'active_courses_count': active_courses_count,
        'inactive_courses_count': inactive_courses_count,
        'total_enrollments': total_enrollments,
        
        # Payment Settings Data
        'payment_settings': payment_settings,
        
        # ========== SUBSCRIPTION MANAGEMENT DATA ==========
        'subscriptions': subscriptions_page,
        'expiring_subscriptions': expiring_subscriptions_page,
        'recent_subscription_activities': recent_subscription_activities,
        'students_needing_subscriptions': students_needing_subscriptions,
        
        # Subscription Statistics
        'total_subscriptions': total_subscriptions,
        'active_subscriptions_count': active_subscriptions_count,
        'expired_subscriptions_count': expired_subscriptions_count,
        'expiring_soon_count': expiring_soon_count,
        'monthly_revenue': monthly_revenue,
        'new_subscriptions_30_days': new_subscriptions_30_days,
        'students_with_multiple_subs_count': students_with_multiple_subs.count(),
        
        # Organization Subscription Data
        'org_active_subscriptions': org_active_subscriptions,
        'org_total_students': org_total_students,
        'total_organizations': organizations.count(),
        
        # Additional subscription metrics
        'subscription_conversion_rate': round(
            (active_subscriptions_count / students_count * 100) if students_count > 0 else 0, 1
        ),
        'average_subscription_value': round(
            monthly_revenue / active_subscriptions_count if active_subscriptions_count > 0 else 0, 2
        ),
    }
    
    return render(request, 'accounts/admin_dashboard.html', context)

def calculate_quiz_stats(student_ids, courses):
    """
    Helper function to calculate quiz statistics for the teacher dashboard
    """
    from django.db.models import Avg, Count, Q
    from quizzes.models import Quiz, QuizAttempt, Question
    
    # Initialize stats dictionaries
    quiz_stats = {
        'total_quizzes': 0,
        'total_attempts': 0,
        'avg_score': 0,
        'pass_rate': 0
    }
    
    question_stats = {
        'total': 0,
        'multiple_choice': 0,
        'other': 0
    }
    
    # Calculate quiz stats
    if courses.exists():
        quiz_stats['total_quizzes'] = Quiz.objects.filter(course__in=courses).count()
        
        attempts = QuizAttempt.objects.filter(
            student_id__in=student_ids,
            status__in=['completed', 'timed_out']
        )
        
        quiz_stats['total_attempts'] = attempts.count()
        
        if attempts.exists():
            avg_score_result = attempts.aggregate(avg=Avg('score'))
            quiz_stats['avg_score'] = round(avg_score_result['avg'] or 0, 1)
            
            # Calculate pass rate
            passed_attempts = sum(1 for attempt in attempts if attempt.score >= attempt.quiz.passing_score)
            quiz_stats['pass_rate'] = round((passed_attempts / attempts.count() * 100), 1) if attempts.count() > 0 else 0
    
    # Get all quizzes for these courses first
    course_quizzes = Quiz.objects.filter(course__in=courses)
    
    # Then get questions for these quizzes
    questions = Question.objects.filter(quiz__in=course_quizzes)
    
    if questions.exists():
        question_stats['total'] = questions.count()
        question_stats['multiple_choice'] = questions.filter(
            question_type__in=['multiple_choice', 'true_false', 'dropdown']
        ).count()
        question_stats['other'] = question_stats['total'] - question_stats['multiple_choice']
    
    return quiz_stats, question_stats


# Views for students to access their organization benefits

@login_required
def student_organization_dashboard(request):
    """Dashboard view for organization students to see their benefits"""
    
    if not hasattr(request.user, 'student_profile') or not request.user.student_profile.organization:
        messages.error(request, "You are not part of an organization.")
        return redirect('student_dashboard')
    
    student_profile = request.user.student_profile
    organization = student_profile.organization
    
    # Get assigned courses
    course_assignments = StudentCourseAssignment.objects.filter(
        student=request.user,
        organization=organization,
        is_active=True
    ).select_related('course')
    
    # Check placement test access
    placement_test_access = CourseApproval.objects.filter(
        student=request.user,
        is_placement_test_paid=True
    ).exists()
    
    # Get course progress if any
    from courses.models import CourseProgress
    course_progress = CourseProgress.objects.filter(
        user=request.user
    ).select_related('course')
    
    context = {
        'organization': organization,
        'student_profile': student_profile,
        'course_assignments': course_assignments,
        'placement_test_access': placement_test_access,
        'course_progress': course_progress,
        'has_free_access': student_profile.has_free_access,
        'title': f'My Organization: {organization.name}'
    }
    
    return render(request, 'accounts/student_organization_dashboard.html', context)

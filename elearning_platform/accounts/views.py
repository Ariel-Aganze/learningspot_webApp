from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, authenticate
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.urls import reverse
from django.utils import timezone
from django.db.models import Q, Count
from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage

from courses.models import Assignment, Course, CourseMaterial, CourseProgress
from events.forms import EventForm
from events.models import TimeOption
 
from .models import CoursePeriod, Organization, StudentCourseAssignment, User, StudentProfile, PaymentProof
from .forms import (
    CoursePeriodForm,
    EnhancedOrganizationForm,
    EnhancedStudentCreationForm,
    PasswordChangeForm,
    StudentCreationForm,
    StudentProfileUpdateForm,
    TeacherProfileUpdateForm,
    UserRegisterForm, 
    OrganizationForm, 
    CustomAuthenticationForm, 
    PaymentProofForm,
    TeacherAssignmentForm,
    TeacherCreateForm
)
from django.db.models import Max

from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.contrib.auth import get_user_model
from django.conf import settings
from django.urls import reverse
from .models import User, StudentProfile, Organization, CourseApproval
from datetime import datetime, timedelta  

from django.conf import settings
from django.http import JsonResponse
from pathlib import Path
import mimetypes
from django.utils import timezone
from datetime import datetime

import json
from django.utils import timezone
from django.db.models import Q
from events.models import Event, Timesheet
from quizzes.models import Quiz, QuizAttempt, QuizAnswer, Question
from courses.models import CourseMaterial, Course, Assignment, AssignmentSubmission

from django.contrib.auth import update_session_auth_hash
from .forms import AdminUserCreationForm, UserRoleChangeForm, UserEditForm, AdminPasswordResetForm
from django.contrib.auth import logout

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.utils import timezone
import json
import logging
from django.db import transaction
from django.views.decorators.http import require_http_methods



logger = logging.getLogger(__name__)




def is_admin(user):
    return user.is_staff or user.is_superuser

def is_teacher(user):
    return user.user_type == 'teacher'

def signup_view(request):
    if request.method == 'POST':
        form = UserRegisterForm(request.POST)
        
        if form.is_valid():
            user = form.save()
            
            # Create student profile for the new user
            StudentProfile.objects.create(user=user)
            
            # Try to send notifications if the notification system is configured
            try:
                # Only send notifications if SITE_URL is configured
                if hasattr(settings, 'SITE_URL'):
                    # Send registration confirmation notification
                    try:
                        from notifications.student_notifications import registration_confirmation_notification
                        registration_confirmation_notification(user)
                    except Exception as e:
                        # Log the error but don't stop the registration process
                        print(f"Failed to send student notification: {e}")
                    
                    # Send admin notification about new user
                    try:
                        from notifications.admin_notifications import new_user_registration_notification
                        new_user_registration_notification(user)
                    except Exception as e:
                        # Log the error but don't stop the registration process
                        print(f"Failed to send admin notification: {e}")
            except Exception as e:
                # If there's any error with notifications, just continue
                # The registration is more important than the notifications
                print(f"Notification error: {e}")
            
            # Log the user in immediately after signup
            login(request, user)
            
            # Success message
            messages.success(request, 'Welcome! Your account has been created successfully.')
            
            # Redirect to student dashboard
            return redirect('student_dashboard')
    else:
        form = UserRegisterForm()
    
    return render(request, 'accounts/signup.html', {
        'form': form
    })

import logging

logger = logging.getLogger(__name__)

def login_view(request):
    logger.info(f"Login attempt from IP: {request.META.get('REMOTE_ADDR', 'Unknown')}")
    
    if request.method == 'POST':
        form = CustomAuthenticationForm(request, data=request.POST)
        username = request.POST.get('username', '')
        logger.info(f"Login attempt for username: {username}")
        
        if form.is_valid():
            username = form.cleaned_data.get('username')
            password = form.cleaned_data.get('password')
            user = authenticate(username=username, password=password)
            
            if user is not None:
                logger.info(f"Authentication successful for user: {user.username}, user_type: {user.user_type}")
                
                if not user.is_active:
                    logger.warning(f"Login blocked - inactive user: {user.username}")
                    messages.error(request, 'Your account is deactivated or has expired.')
                    return render(request, 'accounts/login.html', {'form': form})
                
                login(request, user)
                logger.info(f"User {user.username} logged in successfully")
                
                # Redirect based on user type
                if user.is_staff or user.is_superuser:
                    logger.info(f"Redirecting {user.username} to admin dashboard")
                    return redirect('admin_dashboard')
                elif user.user_type == 'teacher':
                    logger.info(f"Redirecting {user.username} to teacher dashboard")
                    return redirect('teacher_dashboard')
                else:
                    logger.info(f"Redirecting {user.username} to student dashboard")
                    # Check if user has student profile
                    if not hasattr(user, 'student_profile'):
                        logger.warning(f"Student {user.username} missing student profile - creating one")
                        StudentProfile.objects.get_or_create(user=user)
                    return redirect('student_dashboard')
            else:
                # Authentication failed
                logger.warning(f"Authentication failed for username: {username}")
                messages.error(request, 'Invalid username or password. Please try again.')
                return render(request, 'accounts/login.html', {'form': form})
        else:
            # Form validation failed
            logger.warning(f"Form validation failed for username: {username}")
            logger.warning(f"Form errors: {form.errors}")
            messages.error(request, 'Please correct the errors below.')
            return render(request, 'accounts/login.html', {'form': form})
    else:
        form = CustomAuthenticationForm()
    
    return render(request, 'accounts/login.html', {'form': form})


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
            from .models import StudentCourseAssignment
            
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
                placement_test = course.quizzes.filter(
                    is_placement_test=True,
                    is_active=True
                ).first()
                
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
        
        # Check for placement tests - ONLY for regular students
        placement_test = course.quizzes.filter(
            is_placement_test=True,
            is_active=True
        ).first()
        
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
        assigned_students = StudentProfile.objects.filter(assigned_teacher=request.user).select_related('user')
        debug_info['assigned_student_count'] = assigned_students.count()
        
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
        student_ids = list(assigned_students.values_list('user_id', flat=True))
        debug_info['student_ids'] = student_ids
        
        courses = Course.objects.none()
        course_ids = set()
        
        # Only process data if there are assigned students
        if student_ids:
            # Get courses with assigned students
            for student_id in student_ids:
                # Get approved payments for each student
                student_payments = PaymentProof.objects.filter(
                    user_id=student_id, 
                    status='approved'
                )
                # Add course IDs to the set
                student_course_ids = list(student_payments.values_list('course_id', flat=True))
                course_ids.update(student_course_ids)
                debug_info[f'student_{student_id}_courses'] = student_course_ids
            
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
                user_id__in=student_ids,
                status__in=['completed', 'timed_out']
            ).select_related('user', 'quiz').order_by('-end_time')[:10]
            debug_info['recent_attempt_count'] = recent_attempts.count()
            
            # Add pending grading flag to each attempt
            for attempt in recent_attempts:
                # Check if this attempt has any answers that need manual grading
                pending_grading = QuizAnswer.objects.filter(
                    attempt=attempt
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
        'assignments': assignments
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
    students = User.objects.filter(user_type='student').order_by('-date_joined')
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
            # Get the student's proficiency level and corresponding price
            if hasattr(subscription.student, 'student_profile') and subscription.student.student_profile.proficiency_level:
                proficiency_level = subscription.student.student_profile.proficiency_level
                course_level = subscription.course.levels.filter(level=proficiency_level).first()
                if course_level:
                    monthly_revenue += float(course_level.price)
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
            if profile.proficiency_level:
                try:
                    course_level = subscription.course.levels.get(level=profile.proficiency_level)
                    subscription.monthly_price = course_level.price
                except:
                    subscription.monthly_price = 0
            else:
                subscription.monthly_price = 0
        else:
            subscription.proficiency_level = None
            subscription.monthly_price = 0
    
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
    
    # Context with paginated data and all management data
    context = {
        # Existing paginated data
        'pending_payments': pending_payments_page,
        'students': students_page,
        'teachers': teachers_page,
        'organizations': organizations_page,
        'assignments': assignments_page,
        'materials': materials_page,
        'now': timezone.now(),
        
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

@login_required
@user_passes_test(is_admin)
def payment_approval(request, payment_id):
    """
    Handle payment approval or rejection with proper error handling for notifications
    """
    payment = get_object_or_404(PaymentProof, id=payment_id)
    action = request.POST.get('action')
    
    if action == 'approve':
        payment.status = 'approved'
        payment.processed_at = timezone.now()
        payment.save()
        
        # Activate the user's account for the course
        messages.success(request, f'Payment for {payment.user.username} has been approved')
        
        # Try to send payment status notification to student
        try:
            from notifications.student_notifications import payment_status_notification
            if hasattr(settings, 'SITE_URL'):
                payment_status_notification(payment)
        except Exception as e:
            print(f"Failed to send student payment notification: {e}")
            # Don't fail the approval process due to email issues
        
        # If payment is for a course with assigned teacher, try to notify teacher too
        try:
            if hasattr(payment.user, 'student_profile') and payment.user.student_profile.assigned_teacher:
                from notifications.teacher_notifications import payment_approval_teacher_notification
                if hasattr(settings, 'SITE_URL'):
                    payment_approval_teacher_notification(payment)
        except Exception as e:
            print(f"Failed to send teacher payment notification: {e}")
            # Don't fail the approval process due to email issues
        
    elif action == 'reject':
        payment.status = 'rejected'
        payment.processed_at = timezone.now()
        payment.save()
        messages.info(request, f'Payment for {payment.user.username} has been rejected')
        
        # Try to send payment status notification to student
        try:
            from notifications.student_notifications import payment_status_notification
            if hasattr(settings, 'SITE_URL'):
                payment_status_notification(payment)
        except Exception as e:
            print(f"Failed to send student payment rejection notification: {e}")
            # Don't fail the rejection process due to email issues
    
    return redirect('admin_dashboard')

@login_required
@user_passes_test(is_admin)
def assign_teacher(request, student_id):
    """
    Assign a teacher to a student and send notifications to both parties
    """
    student = get_object_or_404(User, id=student_id, user_type='student')
    student_profile = get_object_or_404(StudentProfile, user=student)
    
    if request.method == 'POST':
        form = TeacherAssignmentForm(request.POST, instance=student_profile)
        if form.is_valid():
            # Get the previous teacher before saving
            previous_teacher = student_profile.assigned_teacher
            
            # Save the form
            form.save()
            
            # Get the new teacher
            new_teacher = form.cleaned_data.get('assigned_teacher')
            
            # Send notifications for any teacher assignment (first time or change)
            if new_teacher is not None:
                # Teacher has been assigned (either first time or changed)
                if previous_teacher is None:
                    # First time assignment
                    messages.success(request, f'Teacher {new_teacher.get_full_name()} has been assigned to {student.get_full_name()} for the first time')
                elif previous_teacher != new_teacher:
                    # Teacher has been changed
                    messages.success(request, f'Teacher assignment updated: {new_teacher.get_full_name()} is now assigned to {student.get_full_name()} (previously {previous_teacher.get_full_name()})')
                else:
                    # Same teacher reassigned (no change)
                    messages.info(request, f'Teacher {new_teacher.get_full_name()} remains assigned to {student.get_full_name()}')
                    # Still send notifications in case they want to resend
                
                # Send notifications with error handling (for any teacher assignment)
                notification_errors = []
                
                # 1. Notify the admin
                try:
                    from notifications.admin_notifications import student_teacher_assignment_notification
                    if hasattr(settings, 'SITE_URL') and hasattr(settings, 'ADMINS'):
                        student_teacher_assignment_notification(student, new_teacher)
                except Exception as e:
                    notification_errors.append(f"Admin notification: {str(e)}")
                    print(f"Failed to send admin notification: {e}")
                
                # 2. Notify the student (ALWAYS when a teacher is assigned)
                try:
                    from notifications.student_notifications import teacher_assignment_student_notification
                    if hasattr(settings, 'SITE_URL'):
                        teacher_assignment_student_notification(student, new_teacher)
                        messages.info(request, f'✉️ Email notification sent to student: {student.email}')
                except Exception as e:
                    notification_errors.append(f"Student notification: {str(e)}")
                    print(f"Failed to send student notification: {e}")
                
                # 3. Notify the teacher
                try:
                    from notifications.teacher_notifications import student_assignment_notification
                    if hasattr(settings, 'SITE_URL'):
                        student_assignment_notification(student, new_teacher)
                        messages.info(request, f'✉️ Email notification sent to teacher: {new_teacher.email}')
                except Exception as e:
                    notification_errors.append(f"Teacher notification: {str(e)}")
                    print(f"Failed to send teacher notification: {e}")
                
                # Show warning if any notifications failed
                if notification_errors:
                    messages.warning(request, 'Assignment successful but some notifications failed to send. Check email configuration.')
                    for error in notification_errors:
                        print(error)
            
            elif previous_teacher is not None:
                # Teacher has been removed
                messages.info(request, f'Teacher has been removed from {student.get_full_name()}')
                
                # Optionally notify the previous teacher about removal
                try:
                    # You could create a notification for teacher removal if needed
                    # For now, we'll just log it
                    print(f"Teacher {previous_teacher.get_full_name()} removed from student {student.get_full_name()}")
                except Exception as e:
                    print(f"Failed to notify previous teacher: {e}")
            
            else:
                # No teacher was assigned and none is being assigned
                messages.info(request, 'No teacher assignment made.')
                
            return redirect('admin_dashboard')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = TeacherAssignmentForm(instance=student_profile)
    
    # Get all available teachers for the form
    teachers = User.objects.filter(user_type='teacher', is_active=True)
    
    return render(request, 'accounts/assign_teacher.html', {
        'form': form,
        'student': student,
        'teachers': teachers
    })

@login_required
@user_passes_test(is_admin)
def toggle_user_status(request, user_id):
    user = get_object_or_404(User, id=user_id)
    
    if user.is_active:
        user.is_active = False
        status_msg = 'deactivated'
    else:
        user.is_active = True
        status_msg = 'activated'
    
    user.save()
    messages.success(request, f'{user.username}\'s account has been {status_msg}')
    return redirect('admin_dashboard')

@login_required
@user_passes_test(is_admin)
def create_teacher(request):
    if request.method == 'POST':
        form = TeacherCreateForm(request.POST)
        if form.is_valid():
            teacher = form.save()
            
            # Check if any courses were selected
            courses = form.cleaned_data.get('courses', [])
            if courses:
                courses_str = ", ".join([course.title for course in courses])
                messages.success(request, f'Teacher account created successfully. Assigned to courses: {courses_str}')
            else:
                messages.success(request, 'Teacher account created successfully. This teacher can teach all courses.')
                
            return redirect('admin_dashboard')
    else:
        form = TeacherCreateForm()
    
    return render(request, 'accounts/create_teacher.html', {'form': form})

@login_required
@user_passes_test(is_admin)
def set_student_dates(request, student_id):
    student = get_object_or_404(User, id=student_id, user_type='student')
    
    if request.method == 'POST':
        start_date = request.POST.get('start_date')
        end_date = request.POST.get('end_date')
        
        if start_date and end_date:
            student.start_date = start_date
            student.end_date = end_date
            student.save()
            messages.success(request, f'Start and end dates set for {student.username}')
            return redirect('admin_dashboard')
    
    return render(request, 'accounts/set_student_dates.html', {'student': student})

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
            user_id__in=student_ids,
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

@login_required
@user_passes_test(is_admin)
def assign_student_id(request, student_id):
    """View for admin to assign a unique 5-digit Student ID to a student"""
    student = get_object_or_404(User, id=student_id, user_type='student')
    
    # Check if student already has an ID
    if student.student_id:
        messages.info(request, f"Student already has ID: {student.student_id}")
        return redirect('admin_dashboard')
    
    # Find the highest existing student ID and increment by 1, starting from "00000"
    max_id = User.objects.filter(student_id__isnull=False).exclude(student_id='').aggregate(
        Max('student_id')
    )['student_id__max']
    
    if max_id:
        # Convert the highest ID to integer and increment
        try:
            next_id = int(max_id) + 1
        except ValueError:
            # If conversion fails, start from 0
            next_id = 0
    else:
        # If no IDs exist yet, start from 0
        next_id = 0
    
    # Format as 5-digit string with leading zeros
    new_id = f"{next_id:05d}"
    
    # Assign the new ID to the student
    student.student_id = new_id
    student.save()
    
    messages.success(request, f"Student ID {new_id} assigned to {student.get_full_name() or student.username} successfully.")
    return redirect('admin_dashboard')

@login_required
def update_profile(request):
    """View for students to update their profile information and password"""
    # Check if user is a student
    if not request.user.user_type == 'student':
        messages.error(request, "Only students can access this page.")
        return redirect('home')
    
    # Handle profile update form
    if request.method == 'POST':
        if 'update_profile' in request.POST:
            profile_form = StudentProfileUpdateForm(request.POST, instance=request.user)
            password_form = PasswordChangeForm(user=request.user)
            
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, "Your profile has been updated successfully!")
                return redirect('update_profile')
                
        # Handle password change form
        elif 'change_password' in request.POST:
            profile_form = StudentProfileUpdateForm(instance=request.user)
            password_form = PasswordChangeForm(request.user, request.POST)
            
            if password_form.is_valid():
                password_form.save()
                # Re-authenticate the user with new password
                from django.contrib.auth import update_session_auth_hash
                update_session_auth_hash(request, request.user)  # Keep the user logged in
                messages.success(request, "Your password has been changed successfully!")
                return redirect('update_profile')
    else:
        profile_form = StudentProfileUpdateForm(instance=request.user)
        password_form = PasswordChangeForm(user=request.user)
    
    return render(request, 'accounts/update_profile.html', {
        'profile_form': profile_form,
        'password_form': password_form
    })

@login_required
@user_passes_test(is_teacher)
def teacher_update_profile(request):
    """View for teachers to update their profile information and password"""
    if request.method == 'POST':
        if 'update_profile' in request.POST:
            profile_form = TeacherProfileUpdateForm(request.POST, instance=request.user)
            password_form = PasswordChangeForm(user=request.user)
            
            if profile_form.is_valid():
                profile_form.save()
                messages.success(request, "Your profile has been updated successfully!")
                return redirect('teacher_update_profile')
                
        # Handle password change form
        elif 'change_password' in request.POST:
            profile_form = TeacherProfileUpdateForm(instance=request.user)
            password_form = PasswordChangeForm(request.user, request.POST)
            
            if password_form.is_valid():
                password_form.save()
                # Re-authenticate the user with new password
                from django.contrib.auth import update_session_auth_hash
                update_session_auth_hash(request, request.user)  # Keep the user logged in
                messages.success(request, "Your password has been changed successfully!")
                return redirect('teacher_update_profile')
    else:
        profile_form = TeacherProfileUpdateForm(instance=request.user)
        password_form = PasswordChangeForm(user=request.user)
    
    return render(request, 'accounts/teacher_update_profile.html', {
        'profile_form': profile_form,
        'password_form': password_form
    })

@login_required
@user_passes_test(is_admin)
def set_course_periods(request, student_id):
    """View for admin to set course periods for a student"""
    student = get_object_or_404(User, id=student_id, user_type='student')
    
    # Get all courses the student has access to (via approved payments)
    courses = Course.objects.filter(
        id__in=PaymentProof.objects.filter(
            user=student,
            status='approved'
        ).values_list('course_id', flat=True)
    )
    
    # Get existing course periods for this student
    existing_periods = CoursePeriod.objects.filter(student=student)
    
    if request.method == 'POST':
        # Handle addition of a new course period
        if 'add_period' in request.POST:
            form = CoursePeriodForm(student, request.POST)
            if form.is_valid():
                course_period = form.save(commit=False)
                course_period.student = student
                course_period.save()
                
                # Send notification to admin
                from notifications.admin_notifications import course_period_update_notification
                course_period_update_notification(course_period)
                
                # Send notification to student
                from notifications.student_notifications import course_period_reminder_notification
                course_period_reminder_notification(course_period)
                
                # If student has a teacher assigned, send notification to teacher
                student_profile = StudentProfile.objects.get(user=student)
                if student_profile.assigned_teacher:
                    from notifications.teacher_notifications import course_period_update_teacher_notification
                    course_period_update_teacher_notification(course_period)
                
                messages.success(request, f"Course period added for {student.username} successfully.")
                return redirect('set_course_periods', student_id=student.id)
        
        # Handle editing of an existing course period
        elif 'edit_period' in request.POST:
            period_id = request.POST.get('period_id')
            course_period = get_object_or_404(CoursePeriod, id=period_id, student=student)
            
            form = CoursePeriodForm(student, request.POST, instance=course_period)
            if form.is_valid():
                form.save()
                
                # Send notification to admin
                from notifications.admin_notifications import course_period_update_notification
                course_period_update_notification(course_period)
                
                # Send notification to student
                from notifications.student_notifications import course_period_reminder_notification
                course_period_reminder_notification(course_period)
                
                # If student has a teacher assigned, send notification to teacher
                student_profile = StudentProfile.objects.get(user=student)
                if student_profile.assigned_teacher:
                    from notifications.teacher_notifications import course_period_update_teacher_notification
                    course_period_update_teacher_notification(course_period)
                
                messages.success(request, f"Course period updated for {student.username} successfully.")
                return redirect('set_course_periods', student_id=student.id)
        
        # Handle deletion of a course period
        elif 'delete_period' in request.POST:
            period_id = request.POST.get('period_id')
            course_period = get_object_or_404(CoursePeriod, id=period_id, student=student)
            course_title = course_period.course.title
            course_period.delete()
            messages.success(request, f"Course period for {course_title} deleted successfully.")
            return redirect('set_course_periods', student_id=student.id)
    
    # Create a form for adding a new course period
    form = CoursePeriodForm(student)
    
    # Create forms for editing existing course periods
    edit_forms = []
    for period in existing_periods:
        edit_form = CoursePeriodForm(student, instance=period)
        edit_forms.append({
            'period': period,
            'form': edit_form
        })
    
    return render(request, 'accounts/set_course_periods.html', {
        'student': student,
        'form': form,
        'edit_forms': edit_forms,
        'existing_periods': existing_periods
    })


def forgot_password(request):
    """View for initiating the password reset process"""
    if request.method == 'POST':
        email = request.POST.get('email')
        try:
            user = User.objects.get(email=email)
            # Generate token
            token = default_token_generator.make_token(user)
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            
            # Build the reset URL
            reset_url = request.build_absolute_uri(
                reverse('password_reset_confirm', kwargs={'uidb64': uid, 'token': token})
            )
            
            # Prepare email
            subject = 'Reset Your Password'
            message = render_to_string('accounts/password_reset_email.html', {
                'user': user,
                'reset_url': reset_url,
                'site_name': settings.SITE_NAME,
            })
            
            # Send email
            send_mail(
                subject,
                message,
                settings.DEFAULT_FROM_EMAIL,
                [user.email],
                fail_silently=False,
                html_message=message,
            )
            
            messages.success(request, 'Password reset instructions have been sent to your email.')
            return redirect('password_reset_done')
        except User.DoesNotExist:
            # Don't reveal if the email exists for security reasons
            messages.success(request, 'Password reset instructions have been sent to your email if the account exists.')
            return redirect('password_reset_done')
    
    return render(request, 'accounts/forgot_password.html')

def password_reset_done(request):
    """View shown after password reset email is sent"""
    return render(request, 'accounts/password_reset_done.html')

def password_reset_confirm(request, uidb64, token):
    """View for confirming the reset token and setting new password"""
    try:
        # Decode the user id
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
        
        # Verify token
        if default_token_generator.check_token(user, token):
            if request.method == 'POST':
                # Process the form
                password1 = request.POST.get('password1')
                password2 = request.POST.get('password2')
                
                if password1 and password2 and password1 == password2:
                    # Set new password
                    user.set_password(password1)
                    user.save()
                    messages.success(request, 'Your password has been reset successfully. You can now log in with your new password.')
                    return redirect('login')
                else:
                    messages.error(request, 'Passwords do not match.')
            
            # Show the form
            return render(request, 'accounts/password_reset_confirm.html', {'validlink': True})
        else:
            # Invalid token
            return render(request, 'accounts/password_reset_confirm.html', {'validlink': False})
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        # Invalid user id
        return render(request, 'accounts/password_reset_confirm.html', {'validlink': False})
    
# accounts/views.py

@login_required
@user_passes_test(is_admin)
def create_organization(request):
    """View for admin to create a new organization"""
    if request.method == 'POST':
        form = OrganizationForm(request.POST)
        if form.is_valid():
            organization = form.save()
            messages.success(request, f"Organization '{organization.name}' created successfully.")
            return redirect('admin_dashboard')
    else:
        form = OrganizationForm()
    
    return render(request, 'accounts/organization_form.html', {
        'form': form,
        'title': 'Create Organization'
    })

@login_required
@user_passes_test(is_admin)
def update_organization(request, organization_id):
    """View for updating organization information"""
    organization = get_object_or_404(Organization, id=organization_id)
    
    if request.method == 'POST':
        form = OrganizationForm(request.POST, instance=organization)
        if form.is_valid():
            updated_org = form.save()
            messages.success(request, f"Organization '{updated_org.name}' updated successfully.")
            return redirect('admin_dashboard')  # or redirect to organization detail
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        # Pre-populate form with existing organization data
        form = OrganizationForm(instance=organization)
    
    context = {
        'form': form,
        'organization': organization,
        'title': f'Update Organization: {organization.name}',
        'action': 'update'
    }
    
    return render(request, 'accounts/update_organization_with_students.html', context)

@login_required
@user_passes_test(is_admin)
def set_organization_period(request, organization_id):
    """View for admin to set/update subscription period for an organization"""
    organization = get_object_or_404(Organization, id=organization_id)
    
    if request.method == 'POST':
        start_date = request.POST.get('start_date')
        end_date = request.POST.get('end_date')
        
        if start_date and end_date:
            # Convert to dates
            start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
            end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
            
            if end_date < start_date:
                messages.error(request, "End date cannot be before start date.")
            else:
                organization.start_date = start_date
                organization.end_date = end_date
                organization.save()
                messages.success(request, f"Subscription period for '{organization.name}' set successfully.")
                return redirect('admin_dashboard')
    
    return render(request, 'accounts/set_organization_period.html', {
        'organization': organization
    })


@login_required
@user_passes_test(is_admin)
def create_student(request):
    """Enhanced view for admin to create a student account with organization features"""
    if request.method == 'POST':
        form = EnhancedStudentCreationForm(request.POST)
        if form.is_valid():
            # Get form data
            email = form.cleaned_data.get('email')
            password = form.cleaned_data.get('password')
            first_name = form.cleaned_data.get('first_name')
            last_name = form.cleaned_data.get('last_name')
            organization = form.cleaned_data.get('organization')
            courses = form.cleaned_data.get('courses', [])
            
            try:
                with transaction.atomic():
                    # Create user with student type
                    user = User.objects.create_user(
                        username=email,
                        email=email,
                        password=password,
                        first_name=first_name,
                        last_name=last_name,
                        user_type='student'
                    )
                    
                    # Create student profile
                    student_profile_data = {
                        'user': user,
                        'student_id': form.cleaned_data.get('student_id'),
                        'proficiency_level': form.cleaned_data.get('proficiency_level'),
                        'assigned_teacher': form.cleaned_data.get('assigned_teacher'),
                    }
                    
                    # Add enhanced fields if they exist
                    if organization:
                        student_profile_data['organization'] = organization
                        
                        # PRESERVE LOGIC: Organization students get free access and skip placement test
                        if hasattr(StudentProfile, 'has_free_access'):
                            student_profile_data['has_free_access'] = True
                        if hasattr(StudentProfile, 'is_active'):
                            student_profile_data['is_active'] = True
                            
                        # PRESERVE LOGIC: Auto-assign proficiency level to skip placement test
                        if not student_profile_data.get('proficiency_level'):
                            student_profile_data['proficiency_level'] = 'intermediate'  # Skip placement test
                    
                    student_profile = StudentProfile.objects.create(**student_profile_data)
                    
                    # Handle organization-specific logic
                    if organization:
                        # FIXED: Create placement test approval for organization students (no placement_test_taken field)
                        CourseApproval.objects.create(
                            student=user,
                            course=None,  # General approval for placement test bypass
                            is_placement_test_paid=True,  # PRESERVE LOGIC: They skip placement test
                            approved_by=request.user,
                            payment_amount=0.00,
                            payment_reference=f'ORG_{organization.id}_PLACEMENT_FREE',
                            is_organization_student=True
                            # REMOVED: placement_test_taken (field doesn't exist in database)
                        )
                        
                        # Create course assignments if courses are selected and model exists
                        try:
                            from .models import StudentCourseAssignment
                            for course in courses:
                                StudentCourseAssignment.objects.create(
                                    student=user,
                                    course=course,
                                    organization=organization,
                                    assigned_by=request.user
                                )
                        except ImportError:
                            # StudentCourseAssignment model doesn't exist yet
                            pass
                    else:
                        # For non-organization students, create basic approval if needed
                        if not CourseApproval.objects.filter(student=user, course=None).exists():
                            CourseApproval.objects.create(
                                student=user,
                                course=None,
                                is_placement_test_paid=False,  # They need to pay for placement test
                                approved_by=request.user
                                # REMOVED: placement_test_taken (field doesn't exist in database)
                            )
                    
                    # Send notification
                    try:
                        from notifications.admin_notifications import new_user_registration_notification
                        new_user_registration_notification(user)
                    except ImportError:
                        pass  # Notifications not set up yet
                    
                    success_message = f"Student account for {user.get_full_name()} created successfully."
                    if organization:
                        success_message += f" Organization: {organization.name}"
                        success_message += " (Placement test bypassed for organization student)"
                    if courses:
                        success_message += f" Courses assigned: {len(courses)}"
                        
                    messages.success(request, success_message)
                    return redirect('admin_dashboard')
                    
            except Exception as e:
                messages.error(request, f"Error creating student: {str(e)}")
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = EnhancedStudentCreationForm()
    
    # Get context data
    context = {
        'form': form,
        'organizations': Organization.objects.filter(is_active=True),
        'courses': Course.objects.filter(is_active=True),
        'teachers': User.objects.filter(user_type='teacher', is_active=True),
        'title': 'Create Student Account'
    }
    
    return render(request, 'accounts/create_student.html', context)

@login_required
@user_passes_test(is_admin)
def media_management(request):
    """View for admin to manage media files"""
    
    # Get all media files
    media_root = Path(settings.MEDIA_ROOT)
    files_info = []
    total_size = 0
    
    if media_root.exists():
        for file_path in media_root.rglob('*'):
            if file_path.is_file():
                try:
                    file_stat = file_path.stat()
                    file_size = file_stat.st_size
                    total_size += file_size
                    
                    # Get relative path from media root
                    relative_path = file_path.relative_to(media_root)
                    
                    # Get file info
                    file_info = {
                        'name': file_path.name,
                        'path': str(relative_path),
                        'full_path': str(file_path),
                        'size': file_size,
                        'size_mb': round(file_size / (1024 * 1024), 2),
                        'modified': datetime.fromtimestamp(file_stat.st_mtime),
                        'type': mimetypes.guess_type(str(file_path))[0] or 'unknown',
                        'folder': str(relative_path.parent) if relative_path.parent != Path('.') else 'root'
                    }
                    files_info.append(file_info)
                except (OSError, PermissionError):
                    continue
    
    # Sort by size (largest first) by default
    sort_by = request.GET.get('sort', 'size')
    if sort_by == 'size':
        files_info.sort(key=lambda x: x['size'], reverse=True)
    elif sort_by == 'name':
        files_info.sort(key=lambda x: x['name'].lower())
    elif sort_by == 'modified':
        files_info.sort(key=lambda x: x['modified'], reverse=True)
    elif sort_by == 'type':
        files_info.sort(key=lambda x: x['type'])
    
    # Filter by file type if requested
    file_type = request.GET.get('type', '')
    if file_type:
        if file_type == 'images':
            files_info = [f for f in files_info if f['type'] and f['type'].startswith('image/')]
        elif file_type == 'documents':
            files_info = [f for f in files_info if f['type'] and (f['type'].startswith('application/') or f['type'] == 'text/plain')]
        elif file_type == 'videos':
            files_info = [f for f in files_info if f['type'] and f['type'].startswith('video/')]
        elif file_type == 'audio':
            files_info = [f for f in files_info if f['type'] and f['type'].startswith('audio/')]
    
    # Pagination
    paginator = Paginator(files_info, 20)  # 20 files per page
    page = request.GET.get('page', 1)
    
    try:
        files = paginator.page(page)
    except:
        files = paginator.page(1)
    
    # Calculate total size in different units
    total_size_mb = round(total_size / (1024 * 1024), 2)
    total_size_gb = round(total_size / (1024 * 1024 * 1024), 2)
    
    # Get file type counts
    type_counts = {}
    for file_info in files_info:
        file_type = file_info['type'].split('/')[0] if file_info['type'] and '/' in file_info['type'] else 'other'
        type_counts[file_type] = type_counts.get(file_type, 0) + 1
    
    context = {
        'files': files,
        'total_files': len(files_info),
        'total_size': total_size,
        'total_size_mb': total_size_mb,
        'total_size_gb': total_size_gb,
        'current_sort': sort_by,
        'current_type': file_type,
        'type_counts': type_counts,
    }
    
    return render(request, 'accounts/media_management.html', context)

@login_required
@user_passes_test(is_admin)
def delete_media_file(request):
    """AJAX view to delete a media file"""
    if request.method == 'POST':
        file_path = request.POST.get('file_path')
        
        if not file_path:
            return JsonResponse({'success': False, 'message': 'No file path provided'})
        
        # Security check - ensure the file is within media root
        media_root = Path(settings.MEDIA_ROOT)
        full_path = media_root / file_path
        
        try:
            # Resolve to absolute path and check if it's within media root
            resolved_path = full_path.resolve()
            if not str(resolved_path).startswith(str(media_root.resolve())):
                return JsonResponse({'success': False, 'message': 'Invalid file path'})
            
            if resolved_path.exists() and resolved_path.is_file():
                file_size = resolved_path.stat().st_size
                resolved_path.unlink()  # Delete the file
                
                # Also try to remove empty parent directories
                parent = resolved_path.parent
                try:
                    if parent != media_root and not any(parent.iterdir()):
                        parent.rmdir()
                except OSError:
                    pass  # Directory not empty or other error
                
                return JsonResponse({
                    'success': True, 
                    'message': f'File deleted successfully',
                    'freed_space': round(file_size / (1024 * 1024), 2)  # MB
                })
            else:
                return JsonResponse({'success': False, 'message': 'File not found'})
                
        except Exception as e:
            return JsonResponse({'success': False, 'message': f'Error deleting file: {str(e)}'})
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})

@login_required
@user_passes_test(is_admin)
def bulk_delete_media(request):
    """AJAX view to delete multiple media files"""
    if request.method == 'POST':
        import json
        
        try:
            data = json.loads(request.body)
            file_paths = data.get('file_paths', [])
        except:
            return JsonResponse({'success': False, 'message': 'Invalid JSON data'})
        
        if not file_paths:
            return JsonResponse({'success': False, 'message': 'No files selected'})
        
        media_root = Path(settings.MEDIA_ROOT)
        deleted_count = 0
        total_freed_space = 0
        errors = []
        
        for file_path in file_paths:
            try:
                full_path = media_root / file_path
                resolved_path = full_path.resolve()
                
                # Security check
                if not str(resolved_path).startswith(str(media_root.resolve())):
                    errors.append(f"Invalid path: {file_path}")
                    continue
                
                if resolved_path.exists() and resolved_path.is_file():
                    file_size = resolved_path.stat().st_size
                    resolved_path.unlink()
                    deleted_count += 1
                    total_freed_space += file_size
                    
                    # Try to remove empty parent directory
                    parent = resolved_path.parent
                    try:
                        if parent != media_root and not any(parent.iterdir()):
                            parent.rmdir()
                    except OSError:
                        pass
                else:
                    errors.append(f"File not found: {file_path}")
                    
            except Exception as e:
                errors.append(f"Error deleting {file_path}: {str(e)}")
        
        return JsonResponse({
            'success': True,
            'deleted_count': deleted_count,
            'freed_space': round(total_freed_space / (1024 * 1024), 2),  # MB
            'errors': errors
        })
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})

@login_required
@user_passes_test(is_admin)
def cleanup_orphaned_files(request):
    """Remove files that are no longer referenced in the database"""
    if request.method == 'POST':
        from accounts.models import PaymentProof
        from courses.models import CourseMaterial, AssignmentSubmission
        
        # Get all file paths referenced in the database
        referenced_files = set()
        
        # Payment proof images
        for proof in PaymentProof.objects.exclude(proof_image=''):
            if proof.proof_image:
                referenced_files.add(proof.proof_image.name)
        
        # Course material files
        for material in CourseMaterial.objects.exclude(file=''):
            if material.file:
                referenced_files.add(material.file.name)
        
        # Assignment submission files
        for submission in AssignmentSubmission.objects.exclude(submission_file=''):
            if submission.submission_file:
                referenced_files.add(submission.submission_file.name)
        
        # Get all actual files
        media_root = Path(settings.MEDIA_ROOT)
        actual_files = []
        
        if media_root.exists():
            for file_path in media_root.rglob('*'):
                if file_path.is_file():
                    relative_path = file_path.relative_to(media_root)
                    actual_files.append(str(relative_path))
        
        # Find orphaned files
        orphaned_files = []
        for file_path in actual_files:
            if file_path not in referenced_files:
                orphaned_files.append(file_path)
        
        # Delete orphaned files if confirmed
        if request.POST.get('confirm') == 'true':
            deleted_count = 0
            total_freed_space = 0
            
            for file_path in orphaned_files:
                try:
                    full_path = media_root / file_path
                    if full_path.exists():
                        file_size = full_path.stat().st_size
                        full_path.unlink()
                        deleted_count += 1
                        total_freed_space += file_size
                except Exception:
                    continue
            
            return JsonResponse({
                'success': True,
                'deleted_count': deleted_count,
                'freed_space': round(total_freed_space / (1024 * 1024), 2)
            })
        else:
            # Just return the count for confirmation
            total_size = 0
            for file_path in orphaned_files:
                try:
                    full_path = media_root / file_path
                    if full_path.exists():
                        total_size += full_path.stat().st_size
                except Exception:
                    continue
            
            return JsonResponse({
                'success': True,
                'orphaned_count': len(orphaned_files),
                'orphaned_size': round(total_size / (1024 * 1024), 2),
                'preview': orphaned_files[:10]  # Show first 10 files as preview
            })
    
    return JsonResponse({'success': False, 'message': 'Invalid request method'})

# Add these views to your accounts/views.py file



@login_required
@user_passes_test(is_admin)
def user_management(request):
    """View for comprehensive user management"""
    
    # Get search and filter parameters
    search_query = request.GET.get('search', '')
    user_type_filter = request.GET.get('user_type', '')
    status_filter = request.GET.get('status', '')
    
    # Base queryset
    users = User.objects.all().order_by('-date_joined')
    
    # Apply search filter
    if search_query:
        users = users.filter(
            Q(username__icontains=search_query) |
            Q(first_name__icontains=search_query) |
            Q(last_name__icontains=search_query) |
            Q(email__icontains=search_query)
        )
    
    # Apply user type filter
    if user_type_filter:
        users = users.filter(user_type=user_type_filter)
    
    # Apply status filter
    if status_filter == 'active':
        users = users.filter(is_active=True)
    elif status_filter == 'inactive':
        users = users.filter(is_active=False)
    elif status_filter == 'staff':
        users = users.filter(is_staff=True)
    elif status_filter == 'superuser':
        users = users.filter(is_superuser=True)
    
    # Pagination
    paginator = Paginator(users, 20)  # Show 20 users per page
    page_number = request.GET.get('page')
    users_page = paginator.get_page(page_number)
    
    # Get user statistics
    total_users = User.objects.count()
    active_users = User.objects.filter(is_active=True).count()
    students_count = User.objects.filter(user_type='student').count()
    teachers_count = User.objects.filter(user_type='teacher').count()
    admins_count = User.objects.filter(user_type='admin').count()
    
    context = {
        'users': users_page,
        'search_query': search_query,
        'user_type_filter': user_type_filter,
        'status_filter': status_filter,
        'user_type_choices': User.USER_TYPE_CHOICES,
        'total_users': total_users,
        'active_users': active_users,
        'students_count': students_count,
        'teachers_count': teachers_count,
        'admins_count': admins_count,
    }
    
    return render(request, 'accounts/user_management.html', context)


@login_required
@user_passes_test(is_admin)
def create_user(request):
    """View for admin to create a new user with any role"""
    
    if request.method == 'POST':
        form = AdminUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            
            # Send notification based on user type
            try:
                if user.user_type == 'student':
                    from notifications.student_notifications import registration_confirmation_notification
                    registration_confirmation_notification(user)
                # Add teacher/admin notifications if needed
                
            except Exception as e:
                print(f"Failed to send registration notification: {e}")
            
            messages.success(
                request, 
                f'{user.get_user_type_display()} "{user.get_full_name() or user.username}" has been created successfully!'
            )
            return redirect('user_management')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = AdminUserCreationForm()
    
    context = {
        'form': form,
        'title': 'Create New User',
        'submit_text': 'Create User'
    }
    
    return render(request, 'accounts/user_form.html', context)


@login_required
@user_passes_test(is_admin)
def edit_user(request, user_id):
    """View for admin to edit user basic information"""
    
    user = get_object_or_404(User, id=user_id)
    
    if request.method == 'POST':
        form = UserEditForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, f'User "{user.get_full_name() or user.username}" has been updated successfully!')
            return redirect('user_management')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = UserEditForm(instance=user)
    
    context = {
        'form': form,
        'user_obj': user,  # Avoid conflict with request.user
        'title': f'Edit User: {user.get_full_name() or user.username}',
        'submit_text': 'Update User'
    }
    
    return render(request, 'accounts/user_form.html', context)


@login_required
@user_passes_test(is_admin)
def change_user_role(request, user_id):
    """View for admin to change user role and permissions"""
    
    user = get_object_or_404(User, id=user_id)
    
    # Prevent admin from changing their own role to avoid lockout
    if user == request.user and request.method == 'POST':
        messages.warning(request, "You cannot change your own role to prevent account lockout.")
        return redirect('user_management')
    
    if request.method == 'POST':
        form = UserRoleChangeForm(request.POST, instance=user)
        if form.is_valid():
            old_user_type = user.user_type
            updated_user = form.save()
            new_user_type = updated_user.user_type
            
            # Log the role change
            if old_user_type != new_user_type:
                messages.success(
                    request, 
                    f'User "{user.get_full_name() or user.username}" role changed from {old_user_type.title()} to {new_user_type.title()}'
                )
            else:
                messages.success(request, f'User "{user.get_full_name() or user.username}" permissions updated successfully!')
            
            return redirect('user_management')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = UserRoleChangeForm(instance=user)
    
    context = {
        'form': form,
        'user_obj': user,
        'title': f'Change Role: {user.get_full_name() or user.username}',
        'submit_text': 'Update Role'
    }
    
    return render(request, 'accounts/user_role_form.html', context)


@login_required
@user_passes_test(is_admin)
def reset_user_password(request, user_id):
    """View for admin to reset user password"""
    
    user = get_object_or_404(User, id=user_id)
    
    if request.method == 'POST':
        form = AdminPasswordResetForm(request.POST)
        if form.is_valid():
            new_password = form.cleaned_data['new_password2']
            user.set_password(new_password)
            user.save()
            
            # If the admin is changing their own password, update the session
            if user == request.user:
                update_session_auth_hash(request, user)
            
            messages.success(
                request, 
                f'Password for "{user.get_full_name() or user.username}" has been reset successfully!'
            )
            return redirect('user_management')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = AdminPasswordResetForm()
    
    context = {
        'form': form,
        'user_obj': user,
        'title': f'Reset Password: {user.get_full_name() or user.username}',
        'submit_text': 'Reset Password'
    }
    
    return render(request, 'accounts/password_reset_form.html', context)


@login_required
@user_passes_test(is_admin)
def delete_user(request, user_id):
    """View for admin to delete a user (with confirmation)"""
    
    user = get_object_or_404(User, id=user_id)
    
    # Prevent admin from deleting themselves
    if user == request.user:
        messages.error(request, "You cannot delete your own account.")
        return redirect('user_management')
    
    if request.method == 'POST':
        username = user.get_full_name() or user.username
        user_type = user.get_user_type_display()
        
        # Delete the user
        user.delete()
        
        messages.success(request, f'{user_type} "{username}" has been deleted successfully!')
        return redirect('user_management')
    
    context = {
        'user_obj': user,
        'title': f'Delete User: {user.get_full_name() or user.username}'
    }
    
    return render(request, 'accounts/delete_user_confirm.html', context)


@login_required
@user_passes_test(is_admin)
def bulk_user_actions(request):
    """View for admin to perform bulk actions on users"""
    
    if request.method == 'POST':
        action = request.POST.get('action')
        user_ids = request.POST.getlist('user_ids')
        
        if not user_ids:
            messages.error(request, 'No users selected.')
            return redirect('user_management')
        
        users = User.objects.filter(id__in=user_ids)
        count = users.count()
        
        if action == 'activate':
            users.update(is_active=True)
            messages.success(request, f'{count} user(s) activated successfully!')
            
        elif action == 'deactivate':
            # Prevent admin from deactivating themselves
            users.exclude(id=request.user.id).update(is_active=False)
            if str(request.user.id) in user_ids:
                messages.warning(request, 'Cannot deactivate your own account.')
            messages.success(request, f'{count} user(s) deactivated successfully!')
            
        elif action == 'delete':
            # Prevent admin from deleting themselves
            users_to_delete = users.exclude(id=request.user.id)
            deleted_count = users_to_delete.count()
            users_to_delete.delete()
            if str(request.user.id) in user_ids:
                messages.warning(request, 'Cannot delete your own account.')
            messages.success(request, f'{deleted_count} user(s) deleted successfully!')
        
        else:
            messages.error(request, 'Invalid action selected.')
    
    return redirect('user_management')

# Add these views to your accounts/views.py file



@login_required
@require_POST
def session_heartbeat(request):
    """
    Handle session heartbeat requests to keep session alive
    """
    try:
        # Update session activity
        request.session['last_activity'] = timezone.now().isoformat()
        request.session.modified = True
        
        # Calculate time until session expires
        timeout = getattr(settings, 'INACTIVE_SESSION_TIMEOUT', 3600)
        last_activity = request.session.get('last_activity')
        
        if last_activity:
            last_activity_time = timezone.datetime.fromisoformat(last_activity)
            if timezone.is_naive(last_activity_time):
                last_activity_time = timezone.make_aware(last_activity_time)
            
            time_remaining = timeout - (timezone.now() - last_activity_time).total_seconds()
        else:
            time_remaining = timeout
        
        return JsonResponse({
            'status': 'success',
            'time_remaining': max(0, int(time_remaining)),
            'session_active': True
        })
        
    except Exception as e:
        logger.error(f"Session heartbeat error: {e}")
        return JsonResponse({
            'status': 'error',
            'message': 'Failed to update session'
        }, status=500)

@login_required
@require_POST
def extend_session(request):
    """
    Extend the user's session
    """
    try:
        # Reset session activity
        now = timezone.now().isoformat()
        request.session['last_activity'] = now
        request.session['session_start_time'] = now  # Reset session start time
        request.session.modified = True
        
        # Log session extension
        logger.info(f"Session extended for user: {request.user.username}")
        
        return JsonResponse({
            'status': 'success',
            'message': 'Session extended successfully',
            'new_timeout': getattr(settings, 'INACTIVE_SESSION_TIMEOUT', 3600)
        })
        
    except Exception as e:
        logger.error(f"Session extension error: {e}")
        return JsonResponse({
            'status': 'error',
            'message': 'Failed to extend session'
        }, status=500)

@login_required
def session_status(request):
    """
    Get current session status information
    """
    try:
        last_activity = request.session.get('last_activity')
        session_start = request.session.get('session_start_time')
        
        if last_activity:
            last_activity_time = timezone.datetime.fromisoformat(last_activity)
            if timezone.is_naive(last_activity_time):
                last_activity_time = timezone.make_aware(last_activity_time)
            
            timeout = getattr(settings, 'INACTIVE_SESSION_TIMEOUT', 3600)
            time_remaining = timeout - (timezone.now() - last_activity_time).total_seconds()
        else:
            time_remaining = getattr(settings, 'INACTIVE_SESSION_TIMEOUT', 3600)
        
        session_info = {
            'user': request.user.username,
            'time_remaining': max(0, int(time_remaining)),
            'session_active': time_remaining > 0,
            'last_activity': last_activity,
            'session_start': session_start,
            'warning_threshold': getattr(settings, 'SESSION_WARNING_TIME', 300)
        }
        
        return JsonResponse(session_info)
        
    except Exception as e:
        logger.error(f"Session status error: {e}")
        return JsonResponse({
            'status': 'error',
            'message': 'Failed to get session status'
        }, status=500)

def secure_logout(request):
    """
    Enhanced logout view with security logging
    """
    if request.user.is_authenticated:
        username = request.user.username
        logger.info(f"User logout: {username}")
        
        # Clear all session data
        request.session.flush()
        
        # Standard Django logout
        logout(request)
        
        messages.success(request, 'You have been logged out successfully.')
    
    return redirect('login')

@login_required  
def force_logout_all_sessions(request):
    """
    Force logout from all sessions (useful for password changes)
    """
    if request.method == 'POST':
        # Get all sessions for this user
        from django.contrib.sessions.models import Session
        from django.contrib.auth import get_user_model
        
        User = get_user_model()
        
        # Clear all sessions for this user
        user_sessions = Session.objects.filter(
            session_data__contains=f'"_auth_user_id":"{request.user.id}"'
        )
        
        session_count = user_sessions.count()
        user_sessions.delete()
        
        # Log the action
        logger.info(f"Force logout all sessions for user: {request.user.username}, sessions cleared: {session_count}")
        
        # Logout current session
        logout(request)
        
        messages.success(request, f'Logged out from all devices ({session_count} sessions cleared).')
        return redirect('login')
    
    return render(request, 'accounts/force_logout_confirm.html')

# Management command view for admins
@login_required
@user_passes_test(is_admin)
def admin_session_management(request):
    """
    Admin view to manage all active sessions
    """
    from django.contrib.sessions.models import Session
    from django.contrib.auth import get_user_model
    
    User = get_user_model()
    
    # Get all active sessions
    active_sessions = Session.objects.filter(expire_date__gte=timezone.now())
    
    session_data = []
    for session in active_sessions:
        try:
            session_dict = session.get_decoded()
            user_id = session_dict.get('_auth_user_id')
            
            if user_id:
                try:
                    user = User.objects.get(id=user_id)
                    last_activity = session_dict.get('last_activity')
                    
                    session_data.append({
                        'session_key': session.session_key,
                        'user': user,
                        'last_activity': last_activity,
                        'expire_date': session.expire_date,
                        'session_age': timezone.now() - session.expire_date + timedelta(seconds=settings.SESSION_COOKIE_AGE)
                    })
                except User.DoesNotExist:
                    # Orphaned session, mark for cleanup
                    session.delete()
                    
        except Exception as e:
            logger.error(f"Error processing session {session.session_key}: {e}")
    
    # Handle session termination
    if request.method == 'POST':
        session_key = request.POST.get('terminate_session')
        if session_key:
            try:
                Session.objects.filter(session_key=session_key).delete()
                messages.success(request, 'Session terminated successfully.')
            except Exception as e:
                messages.error(request, f'Failed to terminate session: {e}')
        
        return redirect('admin_session_management')
    
    context = {
        'active_sessions': session_data,
        'total_sessions': len(session_data)
    }
    
    return render(request, 'accounts/admin_session_management.html', context)




@login_required
@user_passes_test(is_admin)
def create_organization_with_students(request):
    """Enhanced view for creating organization with students"""
    
    if request.method == 'POST':
        organization_form = EnhancedOrganizationForm(request.POST)
        
        # Get student data from POST
        students_data = []
        student_count = int(request.POST.get('student_count', 0))
        
        for i in range(student_count):
            if request.POST.get(f'student_{i}_email'):
                student_data = {
                    'email': request.POST.get(f'student_{i}_email'),
                    'password': request.POST.get(f'student_{i}_password'),
                    'first_name': request.POST.get(f'student_{i}_first_name'),
                    'last_name': request.POST.get(f'student_{i}_last_name'),
                    'student_id': request.POST.get(f'student_{i}_student_id'),
                    'proficiency_level': request.POST.get(f'student_{i}_proficiency_level'),
                    'assigned_teacher': request.POST.get(f'student_{i}_assigned_teacher'),
                    'courses': request.POST.getlist(f'student_{i}_courses'),
                }
                students_data.append(student_data)
        
        if organization_form.is_valid():
            try:
                with transaction.atomic():
                    # Create organization
                    organization = organization_form.save()
                    
                    # Create students
                    created_students = []
                    for student_data in students_data:
                        if student_data['email']:  # Only create if email is provided
                            created_student = create_organization_student(
                                organization, student_data, request.user
                            )
                            if created_student:
                                created_students.append(created_student)
                    
                    # Update organization student count
                    organization.number_of_students = len(created_students)
                    organization.save()
                    
                    messages.success(
                        request, 
                        f"Organization '{organization.name}' created successfully with {len(created_students)} students."
                    )
                    return redirect('admin_dashboard')
                    
            except Exception as e:
                messages.error(request, f"Error creating organization: {str(e)}")
        else:
            messages.error(request, "Please correct the errors in the organization form.")
    
    else:
        organization_form = EnhancedOrganizationForm()
    
    # Get available courses and teachers for the form
    courses = Course.objects.filter(is_active=True)
    teachers = User.objects.filter(user_type='teacher', is_active=True)
    
    context = {
        'organization_form': organization_form,
        'courses': courses,
        'teachers': teachers,
        'title': 'Create Organization with Students'
    }
    
    return render(request, 'accounts/create_organization_with_students.html', context)


# accounts/views.py - Add this missing view

@login_required
@user_passes_test(is_admin)
def update_organization_with_students(request, organization_id):
    """View for updating organization and managing students - simplified version"""
    
    organization = get_object_or_404(Organization, id=organization_id)
    students = StudentProfile.objects.filter(organization=organization).select_related(
        'user', 'assigned_teacher'
    )
    
    if request.method == 'POST':
        action = request.POST.get('action')
        
        if action == 'update_organization':
            # Handle organization update
            org_form = OrganizationForm(request.POST, instance=organization)
            if org_form.is_valid():
                org_form.save()
                messages.success(request, f"Organization '{organization.name}' updated successfully.")
                return redirect('update_organization_with_students', organization_id=organization.id)
        
        elif action == 'add_student':
            # Handle adding new student
            try:
                email = request.POST.get('new_student_email')
                password = request.POST.get('new_student_password') 
                first_name = request.POST.get('new_student_first_name')
                last_name = request.POST.get('new_student_last_name')
                student_id = request.POST.get('new_student_student_id')
                proficiency_level = request.POST.get('new_student_proficiency_level')
                assigned_teacher_id = request.POST.get('new_student_assigned_teacher')
                
                if email and password and first_name and last_name:
                    # Create user
                    user = User.objects.create_user(
                        username=email,
                        email=email,
                        password=password,
                        first_name=first_name,
                        last_name=last_name,
                        user_type='student'
                    )
                    
                    # Get teacher if provided
                    teacher = None
                    if assigned_teacher_id:
                        try:
                            teacher = User.objects.get(id=assigned_teacher_id, user_type='teacher')
                        except User.DoesNotExist:
                            pass
                    
                    # Create student profile
                    student_profile_data = {
                        'user': user,
                        'organization': organization,
                        'student_id': student_id,
                        'proficiency_level': proficiency_level,
                        'assigned_teacher': teacher,
                    }
                    
                    # Add enhanced fields if they exist
                    if hasattr(StudentProfile, 'has_free_access'):
                        student_profile_data['has_free_access'] = True
                    if hasattr(StudentProfile, 'is_active'):
                        student_profile_data['is_active'] = True
                    
                    StudentProfile.objects.create(**student_profile_data)
                    
                    # Create placement test approval
                    CourseApproval.objects.create(
                        student=user,
                        is_placement_test_paid=True,
                        approved_by=request.user,
                        approval_date=timezone.now(),
                        payment_amount=0.00,
                        payment_reference=f'ORG_{organization.id}_PLACEMENT_FREE'
                    )
                    
                    messages.success(request, f"Student '{user.get_full_name()}' added successfully.")
                else:
                    messages.error(request, "Please fill in all required fields.")
                    
            except Exception as e:
                messages.error(request, f"Error adding student: {str(e)}")
        
        elif action == 'update_student':
            # Handle updating existing student
            student_profile_id = request.POST.get('student_id')
            try:
                student_profile = StudentProfile.objects.get(id=student_profile_id, organization=organization)
                
                # Update user info
                student_profile.user.first_name = request.POST.get('first_name', student_profile.user.first_name)
                student_profile.user.last_name = request.POST.get('last_name', student_profile.user.last_name)
                student_profile.user.save()
                
                # Update profile info
                student_profile.student_id = request.POST.get('student_id_field', student_profile.student_id)
                student_profile.proficiency_level = request.POST.get('proficiency_level', student_profile.proficiency_level)
                
                # Update teacher assignment
                teacher_id = request.POST.get('assigned_teacher')
                if teacher_id:
                    try:
                        teacher = User.objects.get(id=teacher_id, user_type='teacher')
                        student_profile.assigned_teacher = teacher
                    except User.DoesNotExist:
                        pass
                else:
                    student_profile.assigned_teacher = None
                
                student_profile.save()
                messages.success(request, f"Student '{student_profile.user.get_full_name()}' updated successfully.")
                
            except StudentProfile.DoesNotExist:
                messages.error(request, "Student not found.")
            except Exception as e:
                messages.error(request, f"Error updating student: {str(e)}")
        
        elif action == 'delete_student':
            # Handle deleting student
            student_profile_id = request.POST.get('student_id')
            try:
                student_profile = StudentProfile.objects.get(id=student_profile_id, organization=organization)
                student_name = student_profile.user.get_full_name()
                
                # Delete the user account (this will cascade to StudentProfile)
                student_profile.user.delete()
                
                messages.success(request, f"Student '{student_name}' deleted successfully.")
            except StudentProfile.DoesNotExist:
                messages.error(request, "Student not found.")
            except Exception as e:
                messages.error(request, f"Error deleting student: {str(e)}")
        
        return redirect('update_organization_with_students', organization_id=organization.id)
    
    else:
        # GET request - show the form
        org_form = OrganizationForm(instance=organization)
    
    # Get available courses and teachers
    courses = Course.objects.filter(is_active=True)
    teachers = User.objects.filter(user_type='teacher', is_active=True)
    
    context = {
        'organization': organization,
        'organization_form': org_form,
        'students': students,
        'courses': courses,
        'teachers': teachers,
        'title': f'Manage Organization: {organization.name}'
    }
    
    return render(request, 'accounts/update_organization_with_students.html', context)


def create_organization_student(organization, student_data, created_by):
    """Helper function to create a student for an organization"""
    
    # Check if email already exists
    if User.objects.filter(email=student_data['email']).exists():
        raise ValueError(f"Email {student_data['email']} already exists")
    
    # Create user
    user = User.objects.create_user(
        username=student_data['email'],
        email=student_data['email'],
        password=student_data['password'],
        first_name=student_data['first_name'],
        last_name=student_data['last_name'],
        user_type='student'
    )
    
    # Create student profile
    teacher = None
    if student_data.get('assigned_teacher'):
        try:
            teacher = User.objects.get(id=student_data['assigned_teacher'], user_type='teacher')
        except User.DoesNotExist:
            pass
    
    student_profile = StudentProfile.objects.create(
        user=user,
        student_id=student_data.get('student_id'),
        proficiency_level=student_data.get('proficiency_level'),
        assigned_teacher=teacher,
        organization=organization,
        has_free_access=True
    )
    
    # Create course assignments
    course_ids = student_data.get('courses', [])
    for course_id in course_ids:
        try:
            course = Course.objects.get(id=course_id)
            assignment = StudentCourseAssignment.objects.create(
                student=user,
                course=course,
                organization=organization,
                assigned_by=created_by
            )
        except Course.DoesNotExist:
            continue
    
    # Create placement test approval for organization students
    CourseApproval.objects.create(
        student=user,
        is_placement_test_paid=True,
        approved_by=created_by,
        approval_date=timezone.now(),
        payment_amount=0.00,
        payment_reference=f'ORG_{organization.id}_PLACEMENT_FREE',
        is_organization_student=True
    )
    
    return student_profile


def update_organization_student(student_profile, post_data, updated_by):
    """Helper function to update a student's information"""
    
    # Update basic info
    student_profile.user.first_name = post_data.get('first_name', student_profile.user.first_name)
    student_profile.user.last_name = post_data.get('last_name', student_profile.user.last_name)
    student_profile.user.save()
    
    # Update profile
    student_profile.student_id = post_data.get('student_id', student_profile.student_id)
    student_profile.proficiency_level = post_data.get('proficiency_level', student_profile.proficiency_level)
    
    # Update teacher assignment
    teacher_id = post_data.get('assigned_teacher')
    if teacher_id:
        try:
            teacher = User.objects.get(id=teacher_id, user_type='teacher')
            student_profile.assigned_teacher = teacher
        except User.DoesNotExist:
            pass
    else:
        student_profile.assigned_teacher = None
    
    student_profile.save()
    
    # Update course assignments
    course_ids = post_data.getlist('courses')
    
    # Remove existing assignments
    StudentCourseAssignment.objects.filter(student=student_profile.user).delete()
    
    # Add new assignments
    for course_id in course_ids:
        try:
            course = Course.objects.get(id=course_id)
            StudentCourseAssignment.objects.create(
                student=student_profile.user,
                course=course,
                organization=student_profile.organization,
                assigned_by=updated_by
            )
        except Course.DoesNotExist:
            continue

@login_required
@user_passes_test(is_admin)
def organization_list(request):
    """View to list all organizations with student counts"""
    
    search = request.GET.get('search', '')
    status = request.GET.get('status', '')
    
    organizations = Organization.objects.annotate(
        student_count=Count('students')
    ).order_by('-created_at')
    
    if search:
        organizations = organizations.filter(
            Q(name__icontains=search) |
            Q(contact_person__icontains=search) |
            Q(contact_email__icontains=search)
        )
    
    if status == 'active':
        organizations = organizations.filter(is_active=True)
    elif status == 'inactive':
        organizations = organizations.filter(is_active=False)
    
    # Paginate results
    paginator = Paginator(organizations, 25)
    page = request.GET.get('page')
    organizations = paginator.get_page(page)
    
    context = {
        'organizations': organizations,
        'search': search,
        'status': status,
        'title': 'Organizations'
    }
    
    return render(request, 'accounts/organization_list.html', context)


@login_required
@user_passes_test(is_admin)
def organization_detail(request, organization_id):
    """View to show detailed organization information with student management"""
    
    organization = get_object_or_404(Organization, id=organization_id)
    
    # Get students safely - remove prefetch for non-existent relationship
    students = StudentProfile.objects.filter(organization=organization).select_related(
        'user', 'assigned_teacher'
    )
    
    # Get statistics - only use fields that exist
    stats = {
        'total_students': students.count(),
        'students_with_teachers': students.exclude(assigned_teacher=None).count(),
    }
    
    # Add enhanced statistics only if fields exist
    try:
        stats['active_students'] = students.filter(is_active=True).count()
    except:
        stats['active_students'] = students.count()  # Fallback if is_active doesn't exist
    
    # Only add course assignment stats if StudentCourseAssignment model exists
    try:
        from .models import StudentCourseAssignment
        stats['total_course_assignments'] = StudentCourseAssignment.objects.filter(
            organization=organization, is_active=True
        ).count()
        stats['unique_courses'] = StudentCourseAssignment.objects.filter(
            organization=organization, is_active=True
        ).values('course').distinct().count()
    except (ImportError, AttributeError):
        # StudentCourseAssignment model doesn't exist yet
        stats['total_course_assignments'] = 0
        stats['unique_courses'] = 0
    
    context = {
        'organization': organization,
        'students': students,
        'stats': stats,
        'title': f'Organization: {organization.name}'
    }
    
    return render(request, 'accounts/organization_detail.html', context)

@login_required
@user_passes_test(is_admin)
@require_http_methods(["POST"])
def bulk_assign_courses(request, organization_id):
    """View to bulk assign courses to multiple students in an organization"""
    
    organization = get_object_or_404(Organization, id=organization_id)
    
    student_ids = request.POST.getlist('student_ids')
    course_ids = request.POST.getlist('course_ids')
    
    if not student_ids or not course_ids:
        messages.error(request, "Please select both students and courses.")
        return redirect('organization_detail', organization_id=organization.id)
    
    try:
        with transaction.atomic():
            success_count = 0
            
            for student_id in student_ids:
                try:
                    student = User.objects.get(id=student_id, user_type='student')
                    
                    for course_id in course_ids:
                        try:
                            course = Course.objects.get(id=course_id)
                            
                            # Create assignment if it doesn't exist
                            assignment, created = StudentCourseAssignment.objects.get_or_create(
                                student=student,
                                course=course,
                                defaults={
                                    'organization': organization,
                                    'assigned_by': request.user,
                                    'is_active': True
                                }
                            )
                            
                            if created:
                                success_count += 1
                                
                        except Course.DoesNotExist:
                            continue
                            
                except User.DoesNotExist:
                    continue
            
            messages.success(
                request, 
                f"Successfully created {success_count} course assignments."
            )
            
    except Exception as e:
        messages.error(request, f"Error during bulk assignment: {str(e)}")
    
    return redirect('organization_detail', organization_id=organization.id)


@login_required
@user_passes_test(is_admin)
def toggle_organization_status(request, organization_id):
    """View to toggle organization active status"""
    
    organization = get_object_or_404(Organization, id=organization_id)
    organization.is_active = not organization.is_active
    organization.save()
    
    status = "activated" if organization.is_active else "deactivated"
    messages.success(request, f"Organization '{organization.name}' has been {status}.")
    
    return redirect('organization_list')


# AJAX Views for dynamic form management

@login_required
@user_passes_test(is_admin)
def get_student_courses_ajax(request, student_id):
    """AJAX view to get courses assigned to a specific student"""
    
    try:
        student = User.objects.get(id=student_id, user_type='student')
        assignments = StudentCourseAssignment.objects.filter(
            student=student, is_active=True
        ).select_related('course')
        
        courses_data = [
            {
                'id': assignment.course.id,
                'title': assignment.course.title,
                'assigned_date': assignment.assigned_date.strftime('%Y-%m-%d')
            }
            for assignment in assignments
        ]
        
        return JsonResponse({'courses': courses_data})
        
    except User.DoesNotExist:
        return JsonResponse({'error': 'Student not found'}, status=404)


@login_required
@user_passes_test(is_admin)
def validate_student_email_ajax(request):
    """AJAX view to validate if student email is available"""
    
    email = request.GET.get('email', '')
    student_id = request.GET.get('student_id', '')  # For updates
    
    if not email:
        return JsonResponse({'available': False, 'message': 'Email is required'})
    
    # Check if email exists for a different user
    existing_user = User.objects.filter(email=email)
    if student_id:
        existing_user = existing_user.exclude(id=student_id)
    
    if existing_user.exists():
        return JsonResponse({
            'available': False, 
            'message': 'This email is already registered'
        })
    
    return JsonResponse({'available': True, 'message': 'Email is available'})


# Enhanced middleware to check organization student access

def check_organization_student_access(user, course=None, placement_test=False):
    """Helper function to check if organization student has free access"""
    
    if not hasattr(user, 'student_profile') or not user.student_profile.organization:
        return False
    
    organization = user.student_profile.organization
    
    # Check if organization subscription is active
    if not organization.is_subscription_active:
        return False
    
    # For placement test access
    if placement_test:
        return user.student_profile.has_free_access
    
    # For course access
    if course:
        return StudentCourseAssignment.objects.filter(
            student=user,
            course=course,
            organization=organization,
            is_active=True
        ).exists()
    
    return user.student_profile.has_free_access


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

@login_required
@user_passes_test(is_admin)
def get_student_data_ajax(request, student_id):
    """AJAX view to get student data for editing - handles both User ID and StudentProfile ID"""
    try:
        # First try to get by StudentProfile ID
        try:
            student_profile = StudentProfile.objects.get(id=student_id)
        except StudentProfile.DoesNotExist:
            # If not found, try to get by User ID (in case student_id is actually user.id)
            try:
                user = User.objects.get(id=student_id, user_type='student')
                student_profile = user.student_profile
            except (User.DoesNotExist, AttributeError):
                return JsonResponse({'error': 'Student not found'}, status=404)
        
        # Build response data with safe field access
        data = {
            'id': student_profile.id,
            'user_id': student_profile.user.id,
            'first_name': student_profile.user.first_name,
            'last_name': student_profile.user.last_name,
            'email': student_profile.user.email,
            'student_id': student_profile.student_id or '',
            'proficiency_level': student_profile.proficiency_level or '',
            'assigned_teacher': student_profile.assigned_teacher.id if student_profile.assigned_teacher else None,
            'organization': student_profile.organization.id if hasattr(student_profile, 'organization') and student_profile.organization else None,
            'courses': [],  # Will be populated below
        }
        
        # Add enhanced fields if they exist
        if hasattr(student_profile, 'has_free_access'):
            data['has_free_access'] = student_profile.has_free_access
        if hasattr(student_profile, 'is_active'):
            data['is_active'] = student_profile.is_active
        if hasattr(student_profile, 'enrollment_date'):
            data['enrollment_date'] = student_profile.enrollment_date.isoformat() if student_profile.enrollment_date else None
            
        # Get course assignments if StudentCourseAssignment model exists
        try:
            from .models import StudentCourseAssignment
            course_assignments = StudentCourseAssignment.objects.filter(
                student=student_profile.user, is_active=True
            ).select_related('course')
            data['courses'] = [
                {
                    'id': assignment.course.id,
                    'title': assignment.course.title,
                    'assigned_date': assignment.assigned_date.isoformat()
                }
                for assignment in course_assignments
            ]
        except (ImportError, AttributeError):
            # StudentCourseAssignment model doesn't exist yet
            data['courses'] = []
        
        return JsonResponse(data)
        
    except Exception as e:
        # Log the error for debugging
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"Error in get_student_data_ajax: {str(e)}")
        
        return JsonResponse({
            'error': 'Error loading student data',
            'details': str(e) if request.user.is_superuser else 'Please try again'
        }, status=500)
    
@login_required
@user_passes_test(is_admin)
def update_payment_settings(request):
    """Update payment settings from admin dashboard"""
    from courses.models import PaymentSettings
    
    if request.method == 'POST':
        # Get or create payment settings
        payment_settings = PaymentSettings.get_settings()
        
        # Update fields from form
        payment_settings.payment_title = request.POST.get('payment_title', 'Payment Instructions')
        payment_settings.reference_format = request.POST.get('reference_format', 'Your full name + Course title')
        payment_settings.mtn_momo_code = request.POST.get('mtn_momo_code', '*182*8*1#')
        payment_settings.mtn_momo_name = request.POST.get('mtn_momo_name', 'E-Learning Platform')
        
        # Save the settings
        payment_settings.save()
        
        messages.success(request, 'Payment settings updated successfully!')
        return redirect('admin_dashboard')
    
    # If not POST, redirect back to admin dashboard
    return redirect('admin_dashboard')
"""courses.views: student views."""
from ._common import (  # noqa: F401
    AssignmentSubmission,
    ContentView,
    Course,
    CourseApproval,
    CourseProgress,
    HAS_ORGANIZATION_MODELS,
    JsonResponse,
    PaymentProof,
    Quiz,
    QuizAttempt,
    StudentCourseAssignment,
    check_course_access_required,
    get_object_or_404,
    login_required,
    messages,
    redirect,
    render,
    timedelta,
    timezone,
)
from .assignments import assignment_submissions

@login_required
@check_course_access_required
def student_course_dashboard(request, slug):
    """
    Student course dashboard with organization support and deadline filtering
    """
    from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
    from django.utils import timezone
    from datetime import timedelta
    from django.contrib import messages
    from django.shortcuts import redirect
    from django.shortcuts import get_object_or_404 as _get
    from ..models import Course as _Course
    if _get(_Course, slug=slug).is_self_paced:
        return redirect('course_learn', slug=slug)
    
    course = get_object_or_404(Course, slug=slug, is_active=True)
    
    # Check if student has access to this course
    has_access = False
    is_organization_student = False
    
    # Import organization models with error handling
    try:
        from accounts.models import StudentCourseAssignment, CourseApproval
        HAS_ORGANIZATION_MODELS = True
    except ImportError:
        HAS_ORGANIZATION_MODELS = False
    
    # Method 1: Check if organization student with assignment
    if HAS_ORGANIZATION_MODELS and hasattr(request.user, 'student_profile'):
        try:
            student_profile = request.user.student_profile
            if (student_profile.organization and 
                StudentCourseAssignment.objects.filter(
                    student=request.user,
                    course=course,
                    organization=student_profile.organization,
                    is_active=True
                ).exists()):
                has_access = True
                is_organization_student = True
                
                # Ensure course approval exists for organization student
                CourseApproval.objects.get_or_create(
                    student=request.user,
                    course=course,
                    defaults={
                        'is_placement_test_paid': True,
                        'approved_by': None,
                        'payment_amount': 0.00,
                        'payment_reference': f'ORG_{student_profile.organization.id}_COURSE_{course.id}_FREE',
                        'is_organization_student': True
                    }
                )
        except (AttributeError, Exception):
            pass
    
    # Method 2: Check if regular student with approved payment
    if not has_access:
        try:
            PaymentProof.objects.get(user=request.user, course=course, status='approved')
            has_access = True
        except PaymentProof.DoesNotExist:
            pass
    
    # Method 3: Check if student has CourseApproval (for existing organization students)
    if not has_access and HAS_ORGANIZATION_MODELS:
        try:
            if CourseApproval.objects.filter(
                student=request.user,
                course=course,
                is_placement_test_paid=True
            ).exists():
                has_access = True
                is_organization_student = True
        except Exception:
            pass
    
    # Deny access if no valid enrollment found
    if not has_access:
        messages.error(request, "You don't have access to this course. Please enroll and complete payment first.")
        return redirect('course_detail', slug=course.slug)
    
    # Get or create course progress
    progress, created = CourseProgress.objects.get_or_create(
        user=request.user,
        course=course,
        defaults={'progress_percentage': 0}
    )
    
    # Get the last login time to determine new content
    last_login = request.user.last_login or (timezone.now() - timedelta(days=7))
    
    # Get current time for deadline filtering
    now = timezone.now()
    
    # ===== MATERIALS SECTION =====
    # Get all course materials (no deadline filtering needed)
    all_materials = course.materials.all().order_by('order')
    materials_count = all_materials.count()
    
    # Get viewed material IDs
    viewed_material_ids = ContentView.objects.filter(
        user=request.user,
        course=course,
        content_type='material'
    ).values_list('content_id', flat=True)
    
    # Mark materials as new if created after last login and not viewed
    for material in all_materials:
        material.is_new = (
            material.created_at > last_login and 
            material.id not in viewed_material_ids
        )
    
    # Count new materials
    new_materials_count = sum(1 for m in all_materials if getattr(m, 'is_new', False))
    
    # ===== ASSIGNMENTS SECTION =====
    # Get assignments - ONLY SHOW ASSIGNMENTS WITH FUTURE DUE DATES
    all_assignments = course.assignments.filter(
        status='published',
        due_date__gt=now  # Only assignments with future due dates
    ).order_by('-due_date')
    assignments_count = all_assignments.count()
    
    # Get viewed assignment IDs
    viewed_assignment_ids = ContentView.objects.filter(
        user=request.user,
        course=course,
        content_type='assignment'
    ).values_list('content_id', flat=True)
    
    # Mark assignments as new and add past due status
    for assignment in all_assignments:
        assignment.is_new = (
            assignment.created_at > last_login and 
            assignment.id not in viewed_assignment_ids
        )
        assignment.is_past_due = assignment.due_date <= now
    
    # Count new assignments
    new_assignments_count = sum(1 for a in all_assignments if getattr(a, 'is_new', False))
    
    # Get assignment submissions for this user
    assignment_submissions = AssignmentSubmission.objects.filter(
        student=request.user,
        assignment__course=course
    ).select_related('assignment')
    
    # Create submissions dictionary for template
    submissions_dict = {}
    for submission in assignment_submissions:
        submissions_dict[submission.assignment_id] = submission
    
    # ===== QUIZZES SECTION =====
    # Get quizzes - ONLY SHOW AVAILABLE QUIZZES (not past deadline)
    initial_quizzes = Quiz.objects.filter(course=course, is_active=True).order_by('-created_at')
    
    # Filter out quizzes that have passed their deadline
    available_quiz_ids = []
    for quiz in initial_quizzes:
        # Include quiz if:
        # 1. No deadline set (always available)
        # 2. Deadline hasn't passed yet
        # 3. Deadline passed but late submission allowed and still within grace period
        if not hasattr(quiz, 'available_until') or not quiz.available_until:
            # No deadline, always available
            available_quiz_ids.append(quiz.id)
        elif quiz.available_until > now:
            # Deadline hasn't passed
            available_quiz_ids.append(quiz.id)
        elif (hasattr(quiz, 'late_submission_allowed') and 
              quiz.late_submission_allowed and
              hasattr(quiz, 'is_late_submission_allowed_now')):
            # Check if still within late submission period
            try:
                if quiz.is_late_submission_allowed_now():
                    available_quiz_ids.append(quiz.id)
            except Exception:
                # If method fails, don't include quiz
                pass
    
    # Get the filtered queryset of available quizzes
    all_quizzes = Quiz.objects.filter(
        id__in=available_quiz_ids, 
        course=course
    ).order_by('-created_at')
    quizzes_count = all_quizzes.count()
    
    # Get viewed quiz IDs
    viewed_quiz_ids = ContentView.objects.filter(
        user=request.user,
        course=course,
        content_type='quiz'
    ).values_list('content_id', flat=True)
    
    # Mark quizzes as new
    for quiz in all_quizzes:
        quiz.is_new = (
            quiz.created_at > last_login and 
            quiz.id not in viewed_quiz_ids
        )
    
    # Count new quizzes
    new_quizzes_count = sum(1 for q in all_quizzes if getattr(q, 'is_new', False))
    
    # Get quiz attempts for this user
    quiz_attempts = QuizAttempt.objects.filter(
        student=request.user,
        quiz__in=all_quizzes
    ).select_related('quiz')
    
    # Create attempts dictionary for template
    attempts_dict = {}
    for attempt in quiz_attempts:
        attempts_dict[attempt.quiz_id] = attempt
    
    # ===== PAGINATION =====
    # Pagination for materials
    materials_paginator = Paginator(all_materials, 10)
    materials_page = request.GET.get('materials_page', 1)
    
    try:
        materials = materials_paginator.page(materials_page)
    except PageNotAnInteger:
        materials = materials_paginator.page(1)
    except EmptyPage:
        materials = materials_paginator.page(materials_paginator.num_pages)
    
    # Pagination for assignments
    assignments_paginator = Paginator(all_assignments, 5)
    assignments_page = request.GET.get('assignments_page', 1)
    
    try:
        assignments = assignments_paginator.page(assignments_page)
    except PageNotAnInteger:
        assignments = assignments_paginator.page(1)
    except EmptyPage:
        assignments = assignments_paginator.page(assignments_paginator.num_pages)
    
    # Pagination for quizzes
    quizzes_paginator = Paginator(all_quizzes, 5)
    quizzes_page = request.GET.get('quizzes_page', 1)
    
    try:
        quizzes = quizzes_paginator.page(quizzes_page)
    except PageNotAnInteger:
        quizzes = quizzes_paginator.page(1)
    except EmptyPage:
        quizzes = quizzes_paginator.page(quizzes_paginator.num_pages)
    
    # ===== PROGRESS CALCULATION =====
    total_items = materials_count + assignments_count + quizzes_count
    completed_items = 0
    
    # Count completed assignments
    completed_items += assignment_submissions.filter(status='graded').count()
    
    # Count completed quizzes
    completed_items += quiz_attempts.filter(completed=True).count()
    
    # Update progress if needed
    if total_items > 0:
        progress_percentage = int((completed_items / total_items) * 100)
        if progress_percentage != progress.progress_percentage:
            progress.progress_percentage = progress_percentage
            
            # Mark as completed if 100%
            if progress_percentage == 100 and progress.status != 'completed':
                progress.status = 'completed'
                progress.completed_at = timezone.now()
            
            progress.save()
    
    # ===== TEMPLATE CONTEXT =====
    context = {
        'course': course,
        'progress': progress,
        'is_organization_student': is_organization_student,
        
        # Materials
        'materials': materials,
        'materials_paginator': materials_paginator,
        'materials_count': materials_count,
        'new_materials_count': new_materials_count,
        
        # Assignments
        'assignments': assignments,
        'assignments_paginator': assignments_paginator,
        'assignments_count': assignments_count,
        'new_assignments_count': new_assignments_count,
        'submissions_dict': submissions_dict,
        
        # Quizzes
        'quizzes': quizzes,
        'quizzes_paginator': quizzes_paginator,
        'quizzes_count': quizzes_count,
        'new_quizzes_count': new_quizzes_count,
        'attempts_dict': attempts_dict
    }
    from accounts.teaching import teacher_for
    from accounts.models import CoursePeriod
    context['teacher'] = teacher_for(request.user, course)
    context['course_period'] = CoursePeriod.objects.filter(student=request.user, course=course).first()
    context['done_count'] = len(submissions_dict) + sum(1 for a in attempts_dict.values() if a and a.status != 'in_progress')
    
    return render(request, 'courses/student_course_dashboard.html', context)

@login_required
def mark_content_viewed(request):
    """
    AJAX endpoint to mark content as viewed by the student
    """
    if request.method == 'POST' and request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        content_type = request.POST.get('content_type')
        content_id = request.POST.get('content_id')
        course_id = request.POST.get('course_id')
        
        if not all([content_type, content_id, course_id]):
            return JsonResponse({'status': 'error', 'message': 'Missing parameters'}, status=400)
        
        try:
            course = Course.objects.get(id=course_id)
            content_view, created = ContentView.objects.get_or_create(
                user=request.user,
                course=course,
                content_type=content_type,
                content_id=content_id
            )
            
            if not created:
                # Update the timestamp if it already exists
                content_view.viewed_at = timezone.now()
                content_view.save()
                
            return JsonResponse({'status': 'success'})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=500)
    
    return JsonResponse({'status': 'error', 'message': 'Invalid request'}, status=400)

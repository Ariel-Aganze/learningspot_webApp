from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.urls import reverse
from django.utils import timezone

from django.db.models import Q
from django.contrib.auth.decorators import login_required, user_passes_test
from quizzes.models import Quiz, QuizAttempt

from .models import Assignment, AssignmentQuestion, AssignmentQuestionAnswer, AssignmentQuestionChoice, AssignmentStudent, AssignmentSubmission, Course, CourseLevel, CourseProgress, CourseMaterial, PaymentSettings
from .forms import AssignmentQuestionChoiceFormSet, AssignmentQuestionFormSet, CourseForm, CourseLevelForm, AssignmentForm, AssignmentSubmissionForm, GradeSubmissionForm, CourseMaterialForm
from accounts.models import PaymentProof, StudentProfile, User
from accounts.forms import PaymentProofForm

from django.http import JsonResponse
from .models import ContentView
from django.db.models import Max
from datetime import timedelta

from django.core.exceptions import ValidationError
import re
from django.db import transaction



def is_admin(user):
    """Check if user is admin or superuser"""
    return user.is_staff or user.is_superuser

def is_teacher(user):
    """Check if user is a teacher"""
    return user.user_type == 'teacher'

def is_teacher_or_admin(user):
    """Check if user is either teacher or admin/superuser"""
    return user.user_type == 'teacher' or user.is_staff or user.is_superuser

def is_student(user):
    """Check if user is a student"""
    return user.user_type == 'student'

def is_active_user(user):
    """Basic check to ensure user is authenticated and active"""
    return user.is_authenticated and user.is_active

# NEW FUNCTION: Helper to determine which courses a teacher can access
def get_teacher_courses(teacher):
    """Helper function to get courses a teacher can teach"""
    # Import here to avoid circular imports
    from accounts.models import TeacherCourse
    
    # First check if teacher has specific course assignments
    teacher_courses = Course.objects.filter(teachers__teacher=teacher)
    
    # If no specific assignments, teacher can teach all courses
    if not teacher_courses.exists():
        return Course.objects.all()
    
    return teacher_courses

def course_list(request):
    courses = Course.objects.filter(is_active=True)
    return render(request, 'courses/course_list.html', {'courses': courses})

def course_detail(request, slug):
    """Public course detail view - only shows active courses"""
    course = get_object_or_404(Course, slug=slug, is_active=True)
    levels = course.levels.all()
    
    # Check if user is admin - admins can see inactive courses
    if request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser):
        # Admin can see any course
        course = get_object_or_404(Course, slug=slug)
        if not course.is_active:
            messages.warning(request, 'This course is currently inactive and not visible to students.')
    
    return render(request, 'courses/course_detail.html', {
        'course': course,
        'levels': levels
    })

@login_required
def course_enroll(request, course_id):
    """
    Handle course enrollment with placement test payment
    """
    course = get_object_or_404(Course, id=course_id, is_active=True)
    
    # Check if user has already submitted payment proof for this course
    existing_payment = PaymentProof.objects.filter(
        user=request.user, 
        course=course
    ).first()
    
    if existing_payment:
        if existing_payment.status == 'pending':
            messages.info(request, 'Your payment is pending approval. Please wait for admin confirmation.')
        elif existing_payment.status == 'approved':
            messages.info(request, 'You are already enrolled in this course.')
        elif existing_payment.status == 'rejected':
            messages.warning(request, 'Your previous payment was rejected. Please submit a new payment proof.')
            # Allow resubmission if rejected
            if request.method != 'POST':
                existing_payment = None  # Allow form to be shown again
        
        if existing_payment and existing_payment.status != 'rejected':
            return redirect('course_detail', slug=course.slug)
    
    # Get payment settings
    try:
        payment_settings = PaymentSettings.get_settings()
    except:
        payment_settings = None
    
    if request.method == 'POST':
        form = PaymentProofForm(request.POST, request.FILES)
        if form.is_valid():
            payment_proof = form.save(commit=False)
            payment_proof.user = request.user
            payment_proof.course = course
            payment_proof.save()
            
            # Try to send notifications but don't fail if they don't work
            try:
                # Send notification to admin about new payment proof
                from notifications.admin_notifications import payment_approval_notification
                if hasattr(settings, 'SITE_URL'):
                    payment_approval_notification(payment_proof)
            except Exception as e:
                print(f"Failed to send payment approval notification: {e}")
            
            try:
                # Send notification to admin about new course enrollment
                from notifications.admin_notifications import course_enrollment_notification
                if hasattr(settings, 'SITE_URL'):
                    course_enrollment_notification(request.user, course)
            except Exception as e:
                print(f"Failed to send course enrollment notification: {e}")
            
            messages.success(request, 'Your payment proof has been submitted successfully. Please wait for admin approval.')
            return redirect('student_dashboard')
    else:
        form = PaymentProofForm()
        
        # Try to send placement test payment notification
        try:
            from notifications.student_notifications import placement_test_payment_notification
            if hasattr(settings, 'SITE_URL'):
                placement_test_payment_notification(request.user, course)
        except Exception as e:
            # Log the error but continue
            print(f"Failed to send placement test payment notification: {e}")
            # Show info message about payment requirement
            if course.placement_test_price:
                messages.info(request, f'Please make a payment of ${course.placement_test_price} for the placement test.')
    
    return render(request, 'courses/course_payment.html', {
        'course': course,
        'form': form,
        'payment_settings': payment_settings
    })


@login_required
def course_payment(request, course_id):
    course = get_object_or_404(Course, id=course_id, is_active=True)
    
    # Get payment settings
    payment_settings = PaymentSettings.get_settings()
    
    if request.method == 'POST':
        form = PaymentProofForm(request.POST, request.FILES)
        if form.is_valid():
            payment_proof = form.save(commit=False)
            payment_proof.user = request.user
            payment_proof.course = course
            payment_proof.save()
            messages.success(request, 'Payment proof uploaded successfully. Awaiting admin approval.')
            return redirect('payment_pending', course_id=course.id)
    else:
        form = PaymentProofForm()
    
    return render(request, 'courses/course_payment.html', {
        'course': course,
        'form': form,
        'payment_settings': payment_settings  # Add payment settings to context
    })

@login_required
def payment_pending(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    return render(request, 'courses/payment_pending.html', {'course': course})

@login_required
@user_passes_test(is_admin)
def course_create(request):
    """Create a new course with proper error handling"""
    if request.method == 'POST':
        form = CourseForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    course = form.save(commit=False)
                    
                    # Generate unique slug before saving
                    course.slug = course.generate_unique_slug()
                    course.save()
                    
                    messages.success(request, f'Course "{course.title}" created successfully!')
                    
                    # Redirect based on whether course is active
                    if course.is_active:
                        # Only redirect to public detail if active
                        return redirect('course_detail', slug=course.slug)
                    else:
                        # Redirect to admin dashboard or course list for inactive courses
                        messages.info(request, 'Course created as inactive. Activate it when ready.')
                        return redirect('admin_dashboard')
                        
            except ValidationError as e:
                messages.error(request, f'Validation error: {e}')
            except Exception as e:
                messages.error(request, f'Error creating course: {str(e)}')
                # Log the full error for debugging
                import logging
                logger = logging.getLogger(__name__)
                logger.error(f"Course creation error: {str(e)}", exc_info=True)
    else:
        form = CourseForm()
    
    return render(request, 'courses/course_form.html', {
        'form': form, 
        'title': 'Create Course'
    })


@login_required
@user_passes_test(is_admin)
def course_update(request, course_id):
    """Update course with proper slug handling"""
    course = get_object_or_404(Course, id=course_id)
    old_slug = course.slug
    
    if request.method == 'POST':
        form = CourseForm(request.POST, instance=course)
        if form.is_valid():
            try:
                with transaction.atomic():
                    updated_course = form.save(commit=False)
                    
                    # Check if title changed and regenerate slug if needed
                    if updated_course.title != Course.objects.get(pk=course.pk).title:
                        updated_course.slug = updated_course.generate_unique_slug()
                        messages.info(request, f'Slug updated from "{old_slug}" to "{updated_course.slug}"')
                    
                    updated_course.save()
                    messages.success(request, f'Course "{updated_course.title}" updated successfully!')
                    
                    # Redirect appropriately
                    if updated_course.is_active:
                        return redirect('course_detail', slug=updated_course.slug)
                    else:
                        return redirect('admin_dashboard')
                        
            except Exception as e:
                messages.error(request, f'Error updating course: {str(e)}')
    else:
        form = CourseForm(instance=course)
    
    return render(request, 'courses/course_form.html', {
        'form': form,
        'title': 'Update Course',
        'course': course
    })


@login_required
@user_passes_test(is_admin)
def course_level_create(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    
    if request.method == 'POST':
        form = CourseLevelForm(request.POST)
        if form.is_valid():
            level = form.save(commit=False)
            level.course = course
            level.save()
            messages.success(request, 'Course level created successfully.')
            return redirect('course_detail', slug=course.slug)
    else:
        form = CourseLevelForm()
    
    return render(request, 'courses/course_level_form.html', {
        'form': form,
        'course': course,
        'title': 'Add Course Level'
    })

@login_required
@user_passes_test(is_admin)
def course_level_update(request, level_id):
    level = get_object_or_404(CourseLevel, id=level_id)
    course = level.course
    
    if request.method == 'POST':
        form = CourseLevelForm(request.POST, instance=level)
        if form.is_valid():
            form.save()
            messages.success(request, 'Course level updated successfully.')
            return redirect('course_detail', slug=course.slug)
    else:
        form = CourseLevelForm(instance=level)
    
    return render(request, 'courses/course_level_form.html', {
        'form': form,
        'course': course,
        'level': level,
        'title': 'Update Course Level'
    })

def course_detail_by_id(request, course_id):
    course = get_object_or_404(Course, id=course_id, is_active=True)
    levels = course.levels.all()
    return render(request, 'courses/course_detail.html', {
        'course': course,
        'levels': levels
    })

@login_required
def student_course_dashboard(request, slug):
    from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
    
    course = get_object_or_404(Course, slug=slug, is_active=True)
    
    # Verify the student is enrolled in this course
    payment = get_object_or_404(PaymentProof, user=request.user, course=course, status='approved')
    
    # Get or create course progress
    progress, created = CourseProgress.objects.get_or_create(
        user=request.user,
        course=course
    )
    
    # Get the last login time to determine new content
    # If not available, use 7 days ago as default
    last_login = request.user.last_login or (timezone.now() - timedelta(days=2))
    
    # Get course materials with "new" flag
    all_materials = course.materials.all().order_by('order')
    materials_count = all_materials.count()
    
    # Get viewed content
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
    
    # Get assignments with "new" flag
    all_assignments = course.assignments.all().order_by('-due_date')
    assignments_count = all_assignments.count()
    
    # Get viewed assignments
    viewed_assignment_ids = ContentView.objects.filter(
        user=request.user,
        course=course,
        content_type='assignment'
    ).values_list('content_id', flat=True)
    
    # Mark assignments as new
    for assignment in all_assignments:
        assignment.is_new = (
            assignment.created_at > last_login and 
            assignment.id not in viewed_assignment_ids
        )
    
    # Count new assignments
    new_assignments_count = sum(1 for a in all_assignments if getattr(a, 'is_new', False))
    
    # Get assignment submissions for this user
    assignment_submissions = AssignmentSubmission.objects.filter(
        student=request.user,
        assignment__course=course
    ).select_related('assignment')
    
    # Create a dictionary that maps assignment IDs to their submissions
    submissions_dict = {}
    for submission in assignment_submissions:
        submissions_dict[submission.assignment_id] = submission
    
    # Get quizzes related to this course with "new" flag
    all_quizzes = Quiz.objects.filter(course=course).order_by('-created_at')
    quizzes_count = all_quizzes.count()
    
    # Get viewed quizzes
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
    
    # Get quiz attempts and organize them by quiz ID - Here's the fix!
    # Changed 'user' to 'student' to match the database field name
    quiz_attempts = QuizAttempt.objects.filter(
        student=request.user,  # Changed from user=request.user
        quiz__in=all_quizzes
    ).select_related('quiz')
    
    attempts_dict = {}
    for attempt in quiz_attempts:
        attempts_dict[attempt.quiz_id] = attempt
    
    # Pagination for materials
    materials_paginator = Paginator(all_materials, 5)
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
    
    # Calculate overall progress
    total_items = materials_count + assignments_count + quizzes_count
    completed_items = 0
    
    # Count completed assignments
    completed_items += assignment_submissions.filter(status='graded').count()
    
    # Count completed quizzes - Using 'completed' field instead of 'status'
    completed_items += quiz_attempts.filter(completed=True).count()
    
    if total_items > 0:
        progress_percentage = int((completed_items / total_items) * 100)
        if progress_percentage != progress.progress_percentage:
            progress.progress_percentage = progress_percentage
            
            # Mark as completed if 100%
            if progress_percentage == 100 and progress.status != 'completed':
                progress.status = 'completed'
                progress.completed_at = timezone.now()
            
            progress.save()
    
    context = {
        'course': course,
        'progress': progress,
        'materials': materials,
        'materials_paginator': materials_paginator,
        'materials_count': materials_count,
        'new_materials_count': new_materials_count,
        'assignments': assignments,
        'assignments_paginator': assignments_paginator,
        'assignments_count': assignments_count,
        'new_assignments_count': new_assignments_count,
        'submissions_dict': submissions_dict,
        'quizzes': quizzes,
        'quizzes_paginator': quizzes_paginator,
        'quizzes_count': quizzes_count,
        'new_quizzes_count': new_quizzes_count,
        'attempts_dict': attempts_dict
    }

    
    return render(request, 'courses/student_course_dashboard.html', context)

@login_required
@user_passes_test(lambda u: u.user_type == 'teacher')
def teacher_course_management(request, slug):
    course = get_object_or_404(Course, slug=slug)
    
    # UPDATED: Check if teacher has access to this course using the helper function
    teacher_courses = get_teacher_courses(request.user)
    if course not in teacher_courses:
        messages.error(request, "You don't have permission to manage this course.")
        return redirect('teacher_dashboard')
    
    # Verify that this teacher has students assigned to this course
    student_profiles = StudentProfile.objects.filter(
        assigned_teacher=request.user,
        user__payment_proofs__course=course,
        user__payment_proofs__status='approved'
    ).distinct()
    
    # Get course materials
    materials = course.materials.all()
    
    # Get assignments
    assignments = course.assignments.all()
    
    # Get quizzes
    quizzes = Quiz.objects.filter(course=course)
    
    context = {
        'course': course,
        'materials': materials,
        'assignments': assignments,
        'quizzes': quizzes,
        'student_profiles': student_profiles
    }
    
    return render(request, 'courses/teacher_course_management.html', context)

# Course Materials Management Views
@login_required
@user_passes_test(is_teacher_or_admin)
def material_list(request, course_id=None):
    """View for listing course materials, can be filtered by course_id"""
    
    if course_id:
        course = get_object_or_404(Course, id=course_id)
        materials = CourseMaterial.objects.filter(course=course).order_by('order', 'title')
        title = f"Materials for {course.title}"
    else:
        # For admin/teachers, show materials for courses they can access
        if request.user.is_staff or request.user.is_superuser:
            # Admins can see all materials
            materials = CourseMaterial.objects.all().order_by('course__title', 'order', 'title')
        else:
            # UPDATED: Teachers can see materials for courses they can teach
            teacher_courses = get_teacher_courses(request.user)
            materials = CourseMaterial.objects.filter(course__in=teacher_courses).order_by('course__title', 'order', 'title')
        
        title = "All Course Materials"
        course = None
    
    context = {
        'materials': materials,
        'title': title,
        'course': course
    }
    
    return render(request, 'courses/material_list.html', context)

@login_required
@user_passes_test(is_teacher_or_admin)
def material_create(request, course_id=None):
    """
    View for creating a new course material with email notifications to enrolled students
    """
    # If course_id is provided, pre-select that course
    initial_data = {}
    if course_id:
        course = get_object_or_404(Course, id=course_id)
        initial_data = {'course': course}
    
    if request.method == 'POST':
        form = CourseMaterialForm(request.POST, request.FILES)
        if form.is_valid():
            material = form.save()
            messages.success(request, "Learning material created successfully!")
            
            # Get all enrolled students for this course
            enrolled_students = []
            
            # Method 1: Students with approved payments
            from accounts.models import PaymentProof
            approved_payments = PaymentProof.objects.filter(
                course=material.course,
                status='approved'
            ).select_related('user')
            
            for payment in approved_payments:
                if payment.user not in enrolled_students:
                    enrolled_students.append(payment.user)
            
            # Method 2: If using course periods
            try:
                from accounts.models import CoursePeriod
                active_periods = CoursePeriod.objects.filter(
                    course=material.course,
                    start_date__lte=timezone.now().date(),
                    end_date__gte=timezone.now().date()
                ).select_related('student')
                
                for period in active_periods:
                    if period.student not in enrolled_students:
                        enrolled_students.append(period.student)
            except:
                pass
            
            # Send notifications to enrolled students
            notifications_sent = 0
            notification_failures = []
            
            for student in enrolled_students:
                try:
                    from notifications.student_notifications import new_course_material_notification
                    if hasattr(settings, 'SITE_URL'):
                        new_course_material_notification(material, student)
                        notifications_sent += 1
                    else:
                        notification_failures.append(f"{student.username}: SITE_URL not configured")
                except Exception as e:
                    notification_failures.append(f"{student.username}: {str(e)}")
                    print(f"Failed to send material notification to {student.email}: {e}")
            
            # Add notification status to success message
            if enrolled_students:
                if notifications_sent == len(enrolled_students):
                    messages.success(request, 
                        f"📧 All {notifications_sent} enrolled student(s) have been notified about the new material!"
                    )
                elif notifications_sent > 0:
                    messages.warning(request, 
                        f"Material added! Notified {notifications_sent}/{len(enrolled_students)} students. "
                        f"Some notifications failed."
                    )
                else:
                    messages.info(request, 
                        f"Material added but email notifications failed. "
                        f"Students will see it when they log in."
                    )
            
            # Log failures for debugging
            if notification_failures:
                for failure in notification_failures:
                    print(f"Material notification failure: {failure}")
            
            # Redirect back to course management if we came from there
            if course_id:
                return redirect('teacher_course_management', slug=material.course.slug)
            else:
                return redirect('material_list')
    else:
        form = CourseMaterialForm(initial=initial_data)
    
    # Filter course choices for teachers based on which courses they can teach
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        form.fields['course'].queryset = teacher_courses
    
    context = {
        'form': form,
        'title': 'Add Learning Material',
        'course_id': course_id
    }
    
    return render(request, 'courses/material_form.html', context)

@login_required
@user_passes_test(is_teacher_or_admin)
def material_update(request, material_id):
    """View for updating an existing course material"""
    material = get_object_or_404(CourseMaterial, id=material_id)
    
    # UPDATED: For teachers, check if they have access to this course
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if material.course not in teacher_courses:
            messages.error(request, "You don't have permission to edit this material.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        form = CourseMaterialForm(request.POST, request.FILES, instance=material)
        if form.is_valid():
            form.save()
            messages.success(request, "Learning material updated successfully!")
            return redirect('material_list', course_id=material.course.id)
    else:
        form = CourseMaterialForm(instance=material)
    
    # UPDATED: Filter course choices for teachers based on which courses they can teach
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        form.fields['course'].queryset = teacher_courses
    
    context = {
        'form': form,
        'material': material,
        'title': 'Update Learning Material'
    }
    
    return render(request, 'courses/material_form.html', context)

@login_required
@user_passes_test(is_teacher_or_admin)
def material_delete(request, material_id):
    """View for deleting a course material"""
    material = get_object_or_404(CourseMaterial, id=material_id)
    course = material.course
    
    # UPDATED: For teachers, check if they have access to this course
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if course not in teacher_courses:
            messages.error(request, "You don't have permission to delete this material.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        material.delete()
        messages.success(request, "Learning material deleted successfully!")
        
        # Redirect to course management if we have a slug
        if 'course_slug' in request.POST:
            return redirect('teacher_course_management', slug=request.POST['course_slug'])
        else:
            return redirect('material_list', course_id=course.id)
    
    context = {
        'material': material,
        'course': course
    }
    
    return render(request, 'courses/material_confirm_delete.html', context)

# Teacher views for assignments
@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_list(request):
    """View for teachers and admins to see all assignments they can manage"""
    # For admins, show all assignments
    if request.user.is_staff or request.user.is_superuser:
        assignments = Assignment.objects.all().order_by('-created_at')
    else:
        # UPDATED: For teachers, show only assignments for courses they can teach
        teacher_courses = get_teacher_courses(request.user)
        assignments = Assignment.objects.filter(course__in=teacher_courses).order_by('-created_at')
    
    # Get submission counts and questions for each assignment
    for assignment in assignments:
        assignment.submission_count = assignment.submissions.count()
        assignment.ungraded_count = assignment.submissions.filter(status='submitted').count()
        
        # Only prefetch questions if it's a structured questions assignment
        if assignment.submission_type == 'structured_questions':
            assignment.questions_count = assignment.questions.count()
    
    context = {
        'assignments': assignments
    }
    
    return render(request, 'courses/assignment_list.html', context)

# @login_required
# @user_passes_test(is_teacher_or_admin)
# def assignment_create(request):
#     """View for teachers and admins to create a new assignment"""
#     if request.method == 'POST':
#         form = AssignmentForm(request.POST)
#         if form.is_valid():
#             form.save()
#             messages.success(request, "Assignment created successfully!")
#             return redirect('assignment_list')
#     else:
#         form = AssignmentForm()
    
#     # UPDATED: For teachers, limit course choices to courses they can teach
#     if not (request.user.is_staff or request.user.is_superuser):
#         teacher_courses = get_teacher_courses(request.user)
#         form.fields['course'].queryset = teacher_courses
    
#     return render(request, 'courses/assignment_form.html', {
#         'form': form,
#         'title': 'Create Assignment'
#     })

@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_update(request, assignment_id):
    """View for teachers and admins to update an existing assignment"""
    assignment = get_object_or_404(Assignment, id=assignment_id)
    
    # UPDATED: Check permissions for teachers (admins can access any assignment)
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to edit this assignment.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        form = AssignmentForm(request.POST, instance=assignment)
        if form.is_valid():
            form.save()
            messages.success(request, "Assignment updated successfully!")
            return redirect('assignment_list')
    else:
        form = AssignmentForm(instance=assignment)
    
    # UPDATED: For teachers, limit course choices to courses they can teach
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        form.fields['course'].queryset = teacher_courses
    
    return render(request, 'courses/assignment_form.html', {
        'form': form,
        'assignment': assignment,
        'title': 'Update Assignment'
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_submissions(request, assignment_id):
    """View for teachers and admins to see all submissions for an assignment"""
    assignment = get_object_or_404(Assignment, id=assignment_id)
    
    # UPDATED: Check permissions for teachers (admins can access any assignment)
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to view submissions for this assignment.")
            return redirect('teacher_dashboard')
    
    # Get all submissions or filter by teacher's students for teachers
    if request.user.is_staff or request.user.is_superuser:
        submissions = assignment.submissions.all().select_related('student')
    else:
        # Get submissions from students assigned to this teacher
        student_ids = StudentProfile.objects.filter(assigned_teacher=request.user).values_list('user_id', flat=True)
        submissions = assignment.submissions.filter(student_id__in=student_ids).select_related('student')
    
    return render(request, 'courses/assignment_submissions.html', {
        'assignment': assignment,
        'submissions': submissions
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def grade_submission(request, submission_id):
    """View for teachers and admins to grade student submissions"""
    submission = get_object_or_404(AssignmentSubmission, id=submission_id)
    assignment = submission.assignment
    
    # Check permissions for teachers
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to grade this submission.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        form = GradeSubmissionForm(request.POST, instance=submission)
        if form.is_valid():
            graded_submission = form.save(commit=False)
            graded_submission.graded_by = request.user
            graded_submission.graded_at = timezone.now()
            graded_submission.status = 'graded'
            graded_submission.save()
            
            # Send notification to student
            from notifications.student_notifications import assignment_graded_notification
            assignment_graded_notification(graded_submission)
            
            messages.success(request, 'Submission graded successfully.')
            return redirect('assignment_submissions', assignment_id=assignment.id)
    else:
        form = GradeSubmissionForm(instance=submission)
    
    return render(request, 'courses/grade_submission.html', {
        'submission': submission,
        'assignment': assignment,
        'form': form
    })

# Student views for assignments
@login_required
def student_assignments(request, course_slug):
    """View for students to see all assignments for a course that are assigned to them"""
    course = get_object_or_404(Course, slug=course_slug, is_active=True)
    
    # Verify the student is enrolled in the course
    if not PaymentProof.objects.filter(user=request.user, course=course, status='approved').exists():
        messages.error(request, "You are not enrolled in this course.")
        return redirect('student_dashboard')
    
    # Get all assignments for this course that are published AND assigned to this student
    assignments = Assignment.objects.filter(
        course=course, 
        status='published',
        assigned_students__student=request.user  # Only get assignments assigned to this student
    ).distinct()
    
    # Add submission status for each assignment
    for assignment in assignments:
        submission = AssignmentSubmission.objects.filter(
            assignment=assignment,
            student=request.user
        ).first()
        
        if submission:
            assignment.submission_status = submission.status
            assignment.submission_id = submission.id
        else:
            assignment.submission_status = None
        
        # Check if past due
        assignment.is_past_due = assignment.is_past_due()
    
    return render(request, 'courses/student_assignments.html', {
        'course': course,
        'assignments': assignments
    })

@login_required
def assignment_detail(request, assignment_id):
    """View for students to see assignment details and submit work"""
    assignment = get_object_or_404(Assignment, id=assignment_id)
    
    # Verify the student is enrolled in the course
    if not PaymentProof.objects.filter(user=request.user, course=assignment.course, status='approved').exists():
        messages.error(request, "You are not enrolled in this course.")
        return redirect('student_dashboard')
    
    # Verify the student is assigned to this assignment
    if not AssignmentStudent.objects.filter(assignment=assignment, student=request.user).exists():
        messages.error(request, "You are not assigned to this assignment.")
        return redirect('student_assignments', slug=assignment.course.slug)
    
    # Check if assignment is past due
    is_past_due = assignment.is_past_due()
    
    # Check if student has already submitted
    submission = AssignmentSubmission.objects.filter(
        assignment=assignment,
        student=request.user
    ).first()
    
    # For structured questions assignments
    if assignment.submission_type == 'structured_questions':
        # If assignment is past due and no submission exists, don't allow submission
        if is_past_due and not submission:
            messages.warning(request, "The due date for this assignment has passed. You can no longer submit.")
            return render(request, 'courses/assignment_detail.html', {
                'assignment': assignment,
                'is_past_due': is_past_due,
                'submission_closed': True
            })
        
        # If student has already submitted and status is not 'resubmit', show their answers
        if submission and submission.status != 'resubmit':
            # Get all question answers for this submission
            question_answers = submission.question_answers.all()
            
            # If no answers exist yet, create them for viewing purposes
            if not question_answers.exists():
                questions = assignment.questions.all().order_by('order')
                
                # Create a default answer for each question
                for question in questions:
                    AssignmentQuestionAnswer.objects.create(
                        submission=submission,
                        question=question,
                        points_earned=0
                    )
                
                # Refresh the answers
                question_answers = submission.question_answers.all()
            
            questions = assignment.questions.all().order_by('order')
            
            return render(request, 'courses/assignment_detail.html', {
                'assignment': assignment,
                'is_past_due': is_past_due,
                'submission': submission,
                'questions': questions,
                'question_answers': question_answers,
                'view_only': True
            })
        
        # Handle submission of structured questions
        if request.method == 'POST' and (not submission or submission.status == 'resubmit'):
            # Create or update submission
            if not submission:
                submission = AssignmentSubmission(
                    assignment=assignment,
                    student=request.user
                )
                # Set status based on due date
                if is_past_due:
                    submission.status = 'late'
                else:
                    submission.status = 'submitted'
                submission.save()
            
            # Process each question answer
            questions = assignment.questions.all()
            for question in questions:
                # Get or create the answer for this question
                answer, created = AssignmentQuestionAnswer.objects.get_or_create(
                    submission=submission,
                    question=question
                )
                
                # Handle different question types
                if question.question_type == 'multiple_choice':
                    choice_id = request.POST.get(f'question_{question.id}')
                    if choice_id:
                        try:
                            answer.selected_choice = AssignmentQuestionChoice.objects.get(id=choice_id)
                            # Auto-grade if it's a multiple choice question
                            if answer.selected_choice.is_correct:
                                answer.points_earned = question.points
                            else:
                                answer.points_earned = 0
                        except AssignmentQuestionChoice.DoesNotExist:
                            pass
                
                elif question.question_type == 'multi_select':
                    # For multi-select, we need to check multiple choices
                    selected_choices = []
                    correct_choices = []
                    incorrect_selections = 0
                    
                    # Get all possible choices
                    all_choices = question.choices.all()
                    
                    # Track which choices were selected
                    for choice in all_choices:
                        choice_selected = request.POST.get(f'question_{question.id}_choice_{choice.id}') == 'selected'
                        
                        if choice_selected:
                            selected_choices.append(choice.id)
                            if not choice.is_correct:
                                incorrect_selections += 1
                        
                        if choice.is_correct:
                            correct_choices.append(choice.id)
                    
                    # Store the selection
                    answer.multi_select_choices = ','.join([str(c) for c in selected_choices])
                    
                    # Auto-grade: All correct choices selected and no incorrect ones
                    if set(selected_choices) == set(correct_choices) and incorrect_selections == 0:
                        answer.points_earned = question.points
                    else:
                        answer.points_earned = 0
                
                elif question.question_type == 'true_false':
                    is_true = request.POST.get(f'question_{question.id}') == 'true'
                    
                    # Get the choice that corresponds to the answer
                    choices = question.choices.all()
                    selected_choice = None
                    
                    for choice in choices:
                        if (is_true and choice.text.lower() == 'true') or \
                           (not is_true and choice.text.lower() == 'false'):
                            selected_choice = choice
                            break
                    
                    if selected_choice:
                        answer.selected_choice = selected_choice
                        # Auto-grade
                        if selected_choice.is_correct:
                            answer.points_earned = question.points
                        else:
                            answer.points_earned = 0
                
                elif question.question_type in ['short_answer', 'long_answer']:
                    answer.text_answer = request.POST.get(f'question_{question.id}')
                    # These require manual grading, so leave points_earned as 0
                
                elif question.question_type == 'file_upload':
                    if f'question_{question.id}' in request.FILES:
                        answer.file_answer = request.FILES[f'question_{question.id}']
                    # These require manual grading, so leave points_earned as 0
                
                # Save the answer
                answer.save()
            
            messages.success(request, "Assignment submitted successfully!")
            return redirect('student_assignments', slug=assignment.course.slug)
        
        # Display the form with all questions
        questions = assignment.questions.all().order_by('order')
        return render(request, 'courses/assignment_detail.html', {
            'assignment': assignment,
            'is_past_due': is_past_due,
            'questions': questions,
            'submission': submission
        })
    
    # For file upload assignments (original functionality)
    if request.method == 'POST' and (not submission or submission.status == 'resubmit'):
        form = AssignmentSubmissionForm(request.POST, request.FILES, instance=submission)
        if form.is_valid():
            submission = form.save(commit=False)
            submission.assignment = assignment
            submission.student = request.user
            
            # Set status based on due date
            if is_past_due:
                submission.status = 'late'
            else:
                submission.status = 'submitted'
                
            # Store the original filename
            if submission.submission_file:
                submission.submission_file_name = submission.submission_file.name
                
            submission.save()
            messages.success(request, "Assignment submitted successfully!")
            return redirect('student_assignments', slug=assignment.course.slug)
    else:
        form = AssignmentSubmissionForm(instance=submission)
    
    return render(request, 'courses/assignment_detail.html', {
        'assignment': assignment,
        'form': form,
        'is_past_due': is_past_due,
        'submission': submission
    })


@login_required
def submission_detail(request, submission_id):
    """View for students to see their submission details and grades"""
    submission = get_object_or_404(AssignmentSubmission, id=submission_id, student=request.user)
    assignment = submission.assignment
    
    # For structured questions, get all the answers
    question_answers = None
    if assignment.submission_type == 'structured_questions':
        question_answers = submission.question_answers.all()
        questions = assignment.questions.all().order_by('order')
    
    return render(request, 'courses/submission_detail.html', {
        'submission': submission,
        'assignment': assignment,
        'question_answers': question_answers,
        'questions': questions if assignment.submission_type == 'structured_questions' else None
    })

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


@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_create(request):
    """View for teachers and admins to create assignments with email notifications"""
    if request.method == 'POST':
        form = AssignmentForm(request.POST, teacher=request.user)
        if form.is_valid():
            assignment = form.save(commit=False)
            assignment.created_by = request.user
            assignment.save()
            
            # Handle the assigned students from the form
            assigned_students = form.cleaned_data.get('assigned_students', [])
            
            # Determine which students should get the assignment
            students_to_notify = []
            
            if assigned_students:
                # If specific students were selected, assign to them
                for student in assigned_students:
                    AssignmentStudent.objects.create(
                        assignment=assignment,
                        student=student
                    )
                    students_to_notify.append(student)
            else:
                # If no specific students selected, assign to all students in the course
                # who have approved payments
                from accounts.models import PaymentProof
                approved_payments = PaymentProof.objects.filter(
                    course=assignment.course,
                    status='approved'
                ).select_related('user')
                
                for payment in approved_payments:
                    student = payment.user
                    # Only assign to students (not teachers/admins)
                    if student.user_type == 'student':
                        AssignmentStudent.objects.create(
                            assignment=assignment,
                            student=student
                        )
                        students_to_notify.append(student)
            
            # Send email notifications to all assigned students
            from notifications.student_notifications import new_assignment_notification
            notification_count = 0
            for student in students_to_notify:
                try:
                    new_assignment_notification(assignment, student)
                    notification_count += 1
                except Exception as e:
                    # Log the error but continue sending to other students
                    print(f"Failed to send notification to {student.email}: {str(e)}")
            
            # Success message with notification count
            if notification_count > 0:
                messages.success(
                    request, 
                    f'Assignment created successfully! Email notifications sent to {notification_count} student(s).'
                )
            else:
                messages.success(request, 'Assignment created successfully!')
            
            # If structured questions type, redirect to add questions
            if assignment.submission_type == 'structured_questions':
                return redirect('assignment_questions', assignment_id=assignment.id)
            
            return redirect('assignment_list')
    else:
        form = AssignmentForm(teacher=request.user)
    
    return render(request, 'courses/assignment_form.html', {
        'form': form,
        'title': 'Create Assignment'
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_edit(request, assignment_id):
    """View for teachers and admins to edit an existing assignment"""
    assignment = get_object_or_404(Assignment, id=assignment_id)
    
    # Check permissions for teachers
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to edit this assignment.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        form = AssignmentForm(request.POST, instance=assignment, teacher=request.user)
        if form.is_valid():
            assignment = form.save()
            messages.success(request, "Assignment updated successfully!")
            
            # Handle student assignments
            assigned_students = form.cleaned_data.get('assigned_students', [])
            
            # Clear existing assignments
            AssignmentStudent.objects.filter(assignment=assignment).delete()
            
            # Create new assignments
            if assigned_students:
                for student in assigned_students:
                    AssignmentStudent.objects.create(
                        assignment=assignment,
                        student=student
                    )
            else:
                # If no students selected, assign to all students of this teacher
                student_ids = StudentProfile.objects.filter(
                    assigned_teacher=request.user
                ).values_list('user_id', flat=True)
                
                for student_id in student_ids:
                    AssignmentStudent.objects.create(
                        assignment=assignment,
                        student_id=student_id
                    )
            
            # If structured questions type, redirect to edit questions
            if assignment.submission_type == 'structured_questions':
                return redirect('assignment_questions', assignment_id=assignment.id)
            return redirect('assignment_list')
    else:
        form = AssignmentForm(instance=assignment, teacher=request.user)
    
    # For teachers, limit course choices to courses they can teach
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        form.fields['course'].queryset = teacher_courses
    
    return render(request, 'courses/assignment_form.html', {
        'form': form,
        'assignment': assignment,
        'title': 'Edit Assignment'
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_questions(request, assignment_id):
    """View for teachers and admins to add/edit questions for a structured assignment"""
    assignment = get_object_or_404(Assignment, id=assignment_id)
    
    # Check if this is a structured questions assignment
    if assignment.submission_type != 'structured_questions':
        messages.error(request, "This assignment doesn't support structured questions.")
        return redirect('assignment_list')
    
    # Check permissions for teachers
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to edit this assignment.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        formset = AssignmentQuestionFormSet(request.POST, instance=assignment)
        if formset.is_valid():
            questions = formset.save(commit=False)
            
            # Save each question
            for question in questions:
                question.assignment = assignment
                question.save()
            
            # Delete questions marked for deletion
            for obj in formset.deleted_objects:
                obj.delete()
            
            messages.success(request, "Questions updated successfully!")
            
            # Check if total question points match assignment points
            total_question_points = assignment.get_total_question_points()
            if total_question_points != assignment.points:
                messages.warning(request, 
                    f"Total question points ({total_question_points}) don't match assignment points ({assignment.points}). "
                    f"Consider updating either the question points or the assignment total points."
                )
            
            return redirect('assignment_list')
    else:
        formset = AssignmentQuestionFormSet(instance=assignment)
    
    return render(request, 'courses/assignment_questions.html', {
        'assignment': assignment,
        'formset': formset,
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def assignment_question_choices(request, question_id):
    """View for teachers and admins to add/edit choices for a multiple-choice question"""
    question = get_object_or_404(AssignmentQuestion, id=question_id)
    assignment = question.assignment
    
    # Check if this question type supports choices
    if question.question_type not in ['multiple_choice', 'multi_select', 'true_false']:
        messages.error(request, "This question type doesn't support choices.")
        return redirect('assignment_questions', assignment_id=assignment.id)
    
    # Check permissions for teachers
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to edit this question.")
            return redirect('teacher_dashboard')
    
    if request.method == 'POST':
        formset = AssignmentQuestionChoiceFormSet(request.POST, instance=question)
        if formset.is_valid():
            formset.save()
            messages.success(request, "Choices updated successfully!")
            return redirect('assignment_questions', assignment_id=assignment.id)
    else:
        formset = AssignmentQuestionChoiceFormSet(instance=question)
    
    return render(request, 'courses/assignment_question_choices.html', {
        'question': question,
        'assignment': assignment,
        'formset': formset,
    })

@login_required
def assignment_detail(request, assignment_id):
    """View for students to see assignment details and submit work"""
    assignment = get_object_or_404(Assignment, id=assignment_id)
    
    # Verify the student is enrolled in the course
    if not PaymentProof.objects.filter(user=request.user, course=assignment.course, status='approved').exists():
        messages.error(request, "You are not enrolled in this course.")
        return redirect('student_dashboard')
    
    # Check if assignment is past due
    is_past_due = assignment.is_past_due()
    
    # Check if student has already submitted
    submission = AssignmentSubmission.objects.filter(
        assignment=assignment,
        student=request.user
    ).first()
    
    # For structured questions assignments
    if assignment.submission_type == 'structured_questions':
        # If assignment is past due and no submission exists, don't allow submission
        if is_past_due and not submission:
            messages.warning(request, "The due date for this assignment has passed. You can no longer submit.")
            return render(request, 'courses/assignment_detail.html', {
                'assignment': assignment,
                'is_past_due': is_past_due,
                'submission_closed': True
            })
        
        # If student has already submitted and status is not 'resubmit', show their answers
        if submission and submission.status != 'resubmit':
            # Get all question answers for this submission
            question_answers = submission.question_answers.all()
            questions = assignment.questions.all().order_by('order')
            
            return render(request, 'courses/assignment_detail.html', {
                'assignment': assignment,
                'is_past_due': is_past_due,
                'submission': submission,
                'questions': questions,
                'question_answers': question_answers,
                'view_only': True
            })
        
        # Handle submission of structured questions
        if request.method == 'POST' and (not submission or submission.status == 'resubmit'):
            # Create or update submission
            if not submission:
                submission = AssignmentSubmission(
                    assignment=assignment,
                    student=request.user
                )
                # Set status based on due date
                if is_past_due:
                    submission.status = 'late'
                else:
                    submission.status = 'submitted'
                submission.save()
            
            # Process each question answer
            questions = assignment.questions.all()
            for question in questions:
                # Get or create the answer for this question
                answer, created = AssignmentQuestionAnswer.objects.get_or_create(
                    submission=submission,
                    question=question
                )
                
                # Handle different question types
                if question.question_type == 'multiple_choice':
                    choice_id = request.POST.get(f'question_{question.id}')
                    if choice_id:
                        answer.selected_choice = AssignmentQuestionChoice.objects.get(id=choice_id)
                        # Auto-grade if it's a multiple choice question
                        if answer.selected_choice.is_correct:
                            answer.points_earned = question.points
                        else:
                            answer.points_earned = 0
                
                elif question.question_type == 'multi_select':
                    # For multi-select, we need to check multiple choices
                    selected_choices = []
                    correct_choices = []
                    incorrect_selections = 0
                    
                    # Get all possible choices
                    all_choices = question.choices.all()
                    
                    # Track which choices were selected
                    for choice in all_choices:
                        choice_selected = request.POST.get(f'question_{question.id}_choice_{choice.id}') == 'selected'
                        if choice_selected:
                            selected_choices.append(choice)
                            if not choice.is_correct:
                                incorrect_selections += 1
                        if choice.is_correct:
                            correct_choices.append(choice)
                    
                    # Calculate points - full points if all correct choices selected and no incorrect ones
                    # Zero points if any incorrect selections
                    # Partial points based on correct selections if no incorrect ones
                    if incorrect_selections == 0 and selected_choices:
                        correct_selections = sum(1 for c in selected_choices if c.is_correct)
                        if correct_selections == len(correct_choices):
                            # All correct answers selected
                            answer.points_earned = question.points
                        else:
                            # Partial credit
                            answer.points_earned = int((correct_selections / len(correct_choices)) * question.points)
                    else:
                        answer.points_earned = 0
                
                elif question.question_type == 'true_false':
                    answer_value = request.POST.get(f'question_{question.id}')
                    if answer_value:
                        # Find the correct choice based on the true/false value
                        is_true = (answer_value == 'true')
                        
                        # Get the choice that corresponds to the answer
                        choices = question.choices.all()
                        selected_choice = None
                        
                        for choice in choices:
                            if (is_true and choice.text.lower() == 'true') or \
                               (not is_true and choice.text.lower() == 'false'):
                                selected_choice = choice
                                break
                        
                        if selected_choice:
                            answer.selected_choice = selected_choice
                            # Auto-grade
                            if selected_choice.is_correct:
                                answer.points_earned = question.points
                            else:
                                answer.points_earned = 0
                
                elif question.question_type in ['short_answer', 'long_answer']:
                    answer.text_answer = request.POST.get(f'question_{question.id}')
                    # These require manual grading, so leave points_earned as 0
                
                elif question.question_type == 'file_upload':
                    if f'question_{question.id}' in request.FILES:
                        answer.file_answer = request.FILES[f'question_{question.id}']
                    # These require manual grading, so leave points_earned as 0
                
                answer.save()
            
            messages.success(request, "Assignment submitted successfully!")
            return redirect('student_assignments', course_slug=assignment.course.slug)
        
        # Display the form with all questions
        questions = assignment.questions.all().order_by('order')
        return render(request, 'courses/assignment_detail.html', {
            'assignment': assignment,
            'is_past_due': is_past_due,
            'questions': questions,
            'submission': submission
        })
    
    # For file upload assignments (original functionality)
    if request.method == 'POST' and (not submission or submission.status == 'resubmit'):
        form = AssignmentSubmissionForm(request.POST, request.FILES, instance=submission)
        if form.is_valid():
            submission = form.save(commit=False)
            submission.assignment = assignment
            submission.student = request.user
            
            # Set status based on due date
            if is_past_due:
                submission.status = 'late'
            else:
                submission.status = 'submitted'
                
            # Store the original filename
            if submission.submission_file:
                submission.submission_file_name = submission.submission_file.name
                
            submission.save()
            messages.success(request, "Assignment submitted successfully!")
            return redirect('student_assignments', course_slug=assignment.course.slug)
    else:
        form = AssignmentSubmissionForm(instance=submission)
    
    return render(request, 'courses/assignment_detail.html', {
        'assignment': assignment,
        'form': form,
        'is_past_due': is_past_due,
        'submission': submission
    })

@login_required
@user_passes_test(is_teacher_or_admin)
def grade_assignment_submission(request, submission_id):
    """View for teachers and admins to grade a submission"""
    submission = get_object_or_404(AssignmentSubmission, id=submission_id)
    assignment = submission.assignment
    
    # Check permissions for teachers
    if not (request.user.is_staff or request.user.is_superuser):
        teacher_courses = get_teacher_courses(request.user)
        if assignment.course not in teacher_courses:
            messages.error(request, "You don't have permission to grade this submission.")
            return redirect('teacher_dashboard')
    
    # Get all question answers for structured assignments
    question_answers = None
    if assignment.submission_type == 'structured_questions':
        # Try to get answers directly
        question_answers = submission.question_answers.all()
        
        # If no answers found, check if we need to create default answers
        if not question_answers.exists():
            print(f"No answers found for submission {submission.id}, attempting to create default answers")
            questions = assignment.questions.all()
            
            for question in questions:
                # Create a default answer for each question
                answer = AssignmentQuestionAnswer.objects.create(
                    submission=submission,
                    question=question,
                    points_earned=0
                )
                print(f"Created default answer {answer.id} for question {question.id}")
            
            # Refresh the answers
            question_answers = submission.question_answers.all()
    
    if request.method == 'POST':
        # For structured questions, handle grading of each question
        if assignment.submission_type == 'structured_questions':
            total_points = 0
            
            for answer in question_answers:
                points_key = f'points_{answer.id}'
                if points_key in request.POST:
                    try:
                        points = int(request.POST[points_key])
                        # Ensure points are within valid range
                        max_points = answer.question.points
                        if 0 <= points <= max_points:
                            answer.points_earned = points
                            total_points += points
                            answer.save()
                            print(f"Updated answer {answer.id} with {points} points")
                    except ValueError:
                        print(f"Invalid points value for answer {answer.id}")
                        pass
            
            # Set the grade
            submission.grade = total_points
            submission.feedback = request.POST.get('feedback', '')
            submission.status = 'graded'
            submission.graded_at = timezone.now()
            submission.save()
            print(f"Updated submission {submission.id} with total grade {total_points}")
            
            messages.success(request, f"Assignment graded successfully! Student earned {total_points} out of {assignment.points} points.")
            return redirect('assignment_submissions', assignment_id=assignment.id)
        
        # For file uploads, use the original grading form
        else:
            form = GradeSubmissionForm(request.POST, instance=submission)
            if form.is_valid():
                graded_submission = form.save(commit=False)
                graded_submission.status = 'graded'
                graded_submission.graded_at = timezone.now()
                graded_submission.save()
                
                messages.success(request, "Assignment graded successfully!")
                return redirect('assignment_submissions', assignment_id=assignment.id)
    else:
        if assignment.submission_type == 'file_upload':
            form = GradeSubmissionForm(instance=submission)
        else:
            form = None
    
    return render(request, 'courses/grade_submission.html', {
        'submission': submission,
        'assignment': assignment,
        'form': form,
        'question_answers': question_answers,
        # Pass all questions to the template, even if no answers exist yet
        'questions': assignment.questions.all() if assignment.submission_type == 'structured_questions' else None
    })


@login_required
@user_passes_test(is_admin)
def course_admin_detail(request, slug):
    """Admin view for course details - can see inactive courses"""
    course = get_object_or_404(Course, slug=slug)
    levels = course.levels.all()
    
    # Count enrolled students
    from accounts.models import PaymentProof
    enrolled_count = PaymentProof.objects.filter(
        course=course, 
        status='approved'
    ).count()
    
    # Get recent enrollments
    recent_enrollments = PaymentProof.objects.filter(
        course=course
    ).order_by('-created_at')[:5]
    
    return render(request, 'courses/course_admin_detail.html', {
        'course': course,
        'levels': levels,
        'enrolled_count': enrolled_count,
        'recent_enrollments': recent_enrollments
    })

@login_required
@user_passes_test(is_admin)
def toggle_course_status(request, course_id):
    """Toggle course active/inactive status"""
    course = get_object_or_404(Course, id=course_id)
    
    course.is_active = not course.is_active
    course.save()
    
    status = "activated" if course.is_active else "deactivated"
    messages.success(request, f'Course "{course.title}" has been {status}.')
    
    if course.is_active:
        return redirect('course_detail', slug=course.slug)
    else:
        return redirect('admin_dashboard')
    

@login_required
@user_passes_test(is_admin)
def admin_course_list(request):
    """Admin view to see all courses including inactive ones"""
    courses = Course.objects.all().order_by('-created_at')
    
    # Add enrolled count for each course
    from accounts.models import PaymentProof
    for course in courses:
        course.enrolled_count = PaymentProof.objects.filter(
            course=course,
            status='approved'
        ).count()
    
    return render(request, 'courses/admin_course_list.html', {
        'courses': courses
    })
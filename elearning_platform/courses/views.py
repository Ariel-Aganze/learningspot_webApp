from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.urls import reverse
from django.utils import timezone

from django.db.models import Q
from django.contrib.auth.decorators import login_required, user_passes_test
from .decorators import check_course_access_required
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

try:
    from accounts.models import StudentCourseAssignment, CourseApproval
    HAS_ORGANIZATION_MODELS = True
except ImportError:
    HAS_ORGANIZATION_MODELS = False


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

def check_organization_student_access(user, course=None):
    """
    Check if an organization student has free access to a course
    """
    if not HAS_ORGANIZATION_MODELS:
        return False
        
    if not hasattr(user, 'student_profile') or not user.student_profile.organization:
        return False
    
    organization = user.student_profile.organization
    
    # Check if organization subscription is active
    if not organization.is_subscription_active:
        return False
    
    # For general organization access
    if not course:
        return user.student_profile.has_free_access
    
    # For specific course access
    return StudentCourseAssignment.objects.filter(
        student=user,
        course=course,
        organization=organization,
        is_active=True
    ).exists()


def ensure_organization_course_approval(user, course):
    """
    Ensure CourseApproval exists for organization students
    """
    if not HAS_ORGANIZATION_MODELS:
        return False
        
    if not hasattr(user, 'student_profile') or not user.student_profile.organization:
        return False
    
    organization = user.student_profile.organization
    
    # Create or get course approval for organization students
    approval, created = CourseApproval.objects.get_or_create(
        student=user,
        course=course,
        defaults={
            'is_placement_test_paid': True,
            'approved_by': None,
            'payment_amount': 0.00,
            'payment_reference': f'ORG_{organization.id}_COURSE_{course.id}_FREE',
            'is_organization_student': True
        }
    )
    return True

def get_teacher_courses(teacher):
    """Helper function to get courses a teacher can teach"""
    # Import here to avoid circular imports
    try:
        from accounts.models import TeacherCourse
        # Check if teacher has specific course assignments
        teacher_courses = Course.objects.filter(teachers__teacher=teacher)
        
        # If no specific assignments, teacher can teach all courses
        if not teacher_courses.exists():
            return Course.objects.all()
        
        return teacher_courses
    except ImportError:
        # TeacherCourse model doesn't exist, allow all courses
        return Course.objects.all()

def course_list(request):
    courses = Course.objects.filter(is_active=True)
    return render(request, 'courses/course_list.html', {'courses': courses})

def course_detail(request, slug):
    """
    Public course detail view - handles organization students automatically
    """
    course = get_object_or_404(Course, slug=slug, is_active=True)
    levels = course.levels.all()
    
    # Check if user is admin - admins can see inactive courses
    if request.user.is_authenticated and (request.user.is_staff or request.user.is_superuser):
        # Admin can see any course
        course = get_object_or_404(Course, slug=slug)
        if not course.is_active:
            messages.warning(request, 'This course is currently inactive and not visible to students.')
    
    # NEW: Check if user is an organization student with access to this course
    can_access_directly = False
    if request.user.is_authenticated and hasattr(request.user, 'student_profile'):
        if check_organization_student_access(request.user, course):
            can_access_directly = True
            # Ensure the student has proper course approval
            ensure_organization_course_approval(request.user, course)
    
    context = {
        'course': course,
        'levels': levels,
        'can_access_directly': can_access_directly,  # NEW: Pass this to template
    }
    
    return render(request, 'courses/course_detail.html', context)


@login_required
def course_enroll(request, course_id):
    """
    Handle course enrollment with placement test payment.
    UPDATED: Now properly handles per-course placement test payments.
    """
    course = get_object_or_404(Course, id=course_id, is_active=True)
    
    # Check if user is organization student with access to this course
    if check_organization_student_access(request.user, course):
        # Organization student - create course-specific approval
        from accounts.models import CourseApproval
        approval, created = CourseApproval.objects.get_or_create(
            student=request.user,
            course=course,
            defaults={
                'is_placement_test_paid': True,
                'placement_test_payment_date': timezone.now(),
                'is_organization_student': True,
                'placement_test_payment_amount': 0.00,
                'placement_test_payment_reference': f'ORG_FREE_{course.id}'
            }
        )
        
        if created:
            messages.success(request, f'You have been granted access to {course.title} through your organization.')
        
        # Check if placement test is required
        placement_test = course.quizzes.filter(is_placement_test=True, is_active=True).first()
        if placement_test and not approval.placement_test_completed:
            messages.info(request, 'Please take the placement test to determine your level.')
            return redirect('take_placement_test', course_id=course.id)
        
        return redirect('student_course_dashboard', slug=course.slug)
    
    # Regular student enrollment flow
    # Check for existing course-specific payment proof
    existing_payment = PaymentProof.objects.filter(
        user=request.user, 
        course=course
    ).first()
    
    # Check for existing course approval
    from accounts.models import CourseApproval
    course_approval = CourseApproval.objects.filter(
        student=request.user,
        course=course
    ).first()
    
    # Determine enrollment status
    if course_approval and course_approval.is_placement_test_paid:
        # Placement test already paid for this course
        if not course_approval.placement_test_completed:
            messages.info(request, 'Your placement test payment is approved. Please take the placement test.')
            return redirect('take_placement_test', course_id=course.id)
        else:
            # Placement test completed, check subscription
            if course_approval.is_subscription_active:
                messages.info(request, 'You are already enrolled in this course.')
                return redirect('student_course_dashboard', slug=course.slug)
            else:
                messages.info(request, 'Please pay for your subscription to access course content.')
                return redirect('subscription_payment', course_id=course.id)
    
    # Handle existing payment proof statuses
    if existing_payment:
        if existing_payment.status == 'pending':
            messages.info(request, 'Your payment is pending approval. Please wait for admin confirmation.')
            return redirect('course_detail', slug=course.slug)
        elif existing_payment.status == 'approved':
            # Create or update course approval when payment is approved
            approval, created = CourseApproval.objects.get_or_create(
                student=request.user,
                course=course,
                defaults={
                    'is_placement_test_paid': True,
                    'placement_test_payment_date': existing_payment.processed_at or timezone.now(),
                    'placement_test_payment_amount': course.placement_test_price,
                    'placement_test_payment_reference': f'PAYMENT_{existing_payment.id}'
                }
            )
            
            if not approval.placement_test_completed:
                messages.info(request, 'Your payment is approved. Please take the placement test.')
                return redirect('take_placement_test', course_id=course.id)
            else:
                messages.info(request, 'You are already enrolled in this course.')
                return redirect('student_course_dashboard', slug=course.slug)
                
        elif existing_payment.status == 'rejected':
            messages.warning(request, 'Your previous payment was rejected. Please submit a new payment proof.')
            existing_payment = None  # Allow form to be shown again
    
    # Show payment form for new enrollment
    if request.method == 'POST':
        form = PaymentProofForm(request.POST, request.FILES)
        if form.is_valid():
            payment_proof = form.save(commit=False)
            payment_proof.user = request.user
            payment_proof.course = course
            payment_proof.save()
            
            # Send notifications
            try:
                from notifications.admin_notifications import payment_approval_notification
                if hasattr(settings, 'SITE_URL'):
                    payment_approval_notification(payment_proof)
            except Exception as e:
                print(f"Failed to send payment approval notification: {e}")
            
            try:
                from notifications.admin_notifications import course_enrollment_notification
                if hasattr(settings, 'SITE_URL'):
                    course_enrollment_notification(request.user, course)
            except Exception as e:
                print(f"Failed to send course enrollment notification: {e}")
            
            messages.success(request, 'Your payment proof has been submitted successfully. Please wait for admin approval.')
            return redirect('student_dashboard')
    else:
        form = PaymentProofForm()
        
        # Send placement test payment notification
        try:
            from notifications.student_notifications import placement_test_payment_notification
            if hasattr(settings, 'SITE_URL'):
                placement_test_payment_notification(request.user, course)
        except Exception as e:
            print(f"Failed to send placement test payment notification: {e}")
        
        if course.placement_test_price:
            messages.info(request, f'Please make a payment of RWF {course.placement_test_price} for the placement test.')
    
    # Get payment settings
    try:
        payment_settings = PaymentSettings.get_settings()
    except:
        payment_settings = None
    
    context = {
        'course': course,
        'form': form,
        'payment_settings': payment_settings,
        'existing_payment': existing_payment,
    }
    
    return render(request, 'courses/course_enrollment.html', context)


@login_required
def course_payment(request, course_id):
    """
    Course payment view - UPDATED to redirect organization students
    """
    course = get_object_or_404(Course, id=course_id, is_active=True)
    
    # NEW: Check if user is organization student with access to this course
    if check_organization_student_access(request.user, course):
        # Organization student - ensure approval exists and redirect to course
        ensure_organization_course_approval(request.user, course)
        messages.success(request, f'You have been granted access to {course.title} through your organization.')
        return redirect('student_course_dashboard', slug=course.slug)
    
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
        'payment_settings': payment_settings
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
@check_course_access_required
def student_course_dashboard(request, slug):
    """
    Dashboard view for students to access course materials.
    UPDATED: Now checks course-specific placement test completion.
    """
    course = get_object_or_404(Course, slug=slug, is_active=True)
    
    # Import models
    from accounts.models import CourseApproval, StudentCourseAssignment
    
    # Check if user has access to this course
    has_access = False
    is_organization_student = False
    course_approval = None
    
    # Check for CourseApproval
    try:
        course_approval = CourseApproval.objects.get(
            student=request.user,
            course=course
        )
        
        # Check if this is an organization student
        if hasattr(request.user, 'student_profile'):
            student_profile = request.user.student_profile
            if student_profile.organization:
                # Check for organization course assignment
                if StudentCourseAssignment.objects.filter(
                    student=request.user,
                    course=course,
                    organization=student_profile.organization,
                    is_active=True
                ).exists():
                    is_organization_student = True
                    # Organization students only need placement test completion
                    if course_approval.is_placement_test_paid:
                        has_access = True
        
        # Regular students need both placement test and subscription
        if not is_organization_student:
            if course_approval.is_placement_test_paid and course_approval.is_subscription_active:
                has_access = True
    
    except CourseApproval.DoesNotExist:
        # Check if regular student with approved payment (legacy support)
        try:
            payment = PaymentProof.objects.get(
                user=request.user,
                course=course,
                status='approved'
            )
            # Create CourseApproval for legacy payments
            course_approval = CourseApproval.objects.create(
                student=request.user,
                course=course,
                is_placement_test_paid=True,
                placement_test_payment_date=payment.processed_at or timezone.now(),
                placement_test_payment_amount=course.placement_test_price,
                placement_test_payment_reference=f'LEGACY_PAYMENT_{payment.id}'
            )
            has_access = True
        except PaymentProof.DoesNotExist:
            pass
    
    # Deny access if no valid enrollment found
    if not has_access:
        messages.error(request, "You don't have access to this course. Please enroll and complete payment first.")
        return redirect('course_detail', slug=course.slug)
    
    # Check if placement test is required and not completed
    if course_approval and course_approval.is_placement_test_paid and not course_approval.placement_test_completed:
        placement_test = course.quizzes.filter(is_placement_test=True, is_active=True).first()
        if placement_test:
            # Check if student has already taken the placement test
            from quizzes.models import QuizAttempt
            existing_attempt = QuizAttempt.objects.filter(
                student=request.user,
                quiz=placement_test,
                completed=True
            ).first()
            
            if existing_attempt:
                # Update course approval with placement test completion
                course_approval.placement_test_completed = True
                course_approval.placement_test_completion_date = existing_attempt.completed_at
                course_approval.placement_test_score = existing_attempt.score
                
                # Get the proficiency level from student profile
                if hasattr(request.user, 'student_profile'):
                    course_approval.placement_test_level = request.user.student_profile.proficiency_level
                
                course_approval.save()
                
                # For organization students, activate subscription automatically
                if is_organization_student:
                    course_approval.is_subscription_active = True
                    course_approval.subscription_start_date = timezone.now()
                    course_approval.save()
            else:
                messages.warning(request, 'Please complete the placement test before accessing course materials.')
                return redirect('take_placement_test', course_id=course.id)
    
    # Check subscription status for regular students
    if not is_organization_student and course_approval:
        if course_approval.placement_test_completed and not course_approval.is_subscription_active:
            messages.warning(request, 'Your subscription has expired. Please renew to continue accessing course materials.')
            return redirect('subscription_payment', course_id=course.id)
    
    # Get course progress
    from courses.models import CourseProgress, Module, Lesson
    course_progress, created = CourseProgress.objects.get_or_create(
        user=request.user,
        course=course,
        defaults={'progress_percentage': 0}
    )
    
    # Get modules and lessons
    modules = Module.objects.filter(course=course, is_active=True).order_by('order')
    
    # Get completed lessons
    completed_lessons = course_progress.completed_lessons.all()
    
    # Calculate progress for each module
    for module in modules:
        module.lessons_list = Lesson.objects.filter(module=module, is_active=True).order_by('order')
        module.completed_count = 0
        for lesson in module.lessons_list:
            lesson.is_completed = lesson in completed_lessons
            if lesson.is_completed:
                module.completed_count += 1
        module.total_lessons = module.lessons_list.count()
        module.progress_percentage = (module.completed_count / module.total_lessons * 100) if module.total_lessons > 0 else 0
    
    # Get assignments
    from courses.models import Assignment
    assignments = Assignment.objects.filter(course=course, is_active=True).order_by('-created_at')[:5]
    
    # Get quizzes
    from quizzes.models import Quiz
    quizzes = Quiz.objects.filter(
        course=course,
        is_active=True,
        is_placement_test=False
    ).order_by('-created_at')[:5]
    
    # Get announcements
    announcements = course.announcements.filter(is_active=True).order_by('-created_at')[:3]
    
    context = {
        'course': course,
        'course_progress': course_progress,
        'modules': modules,
        'assignments': assignments,
        'quizzes': quizzes,
        'announcements': announcements,
        'completed_lessons': completed_lessons,
        'is_organization_student': is_organization_student,
        'course_approval': course_approval,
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
    
    # Get recent enrollments - FIX: use 'submitted_at' instead of 'created_at'
    recent_enrollments = PaymentProof.objects.filter(
        course=course
    ).order_by('-submitted_at')[:5]
    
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
# courses/decorators.py
from functools import wraps
from django.shortcuts import redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from subscriptions.utils import check_course_access
from courses.models import Course

def check_course_access_required(view_func):
    """
    Decorator to check if student has subscription access to course content
    Only applies to students, other user types pass through
    UPDATED: Skip subscription check for organization students
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        # Only check access for authenticated students
        if request.user.is_authenticated and request.user.user_type == 'student':
            course = None
            
            # Try to get course from different possible URL parameters
            if 'course_id' in kwargs:
                course = get_object_or_404(Course, id=kwargs['course_id'])
            elif 'slug' in kwargs:
                course = get_object_or_404(Course, slug=kwargs['slug'])
            elif 'pk' in kwargs:
                # Sometimes course might be referenced by pk
                course = get_object_or_404(Course, pk=kwargs['pk'])
            
            # If we found a course, check access
            if course:
                # NEW: Check if user is organization student first
                if (hasattr(request.user, 'student_profile') and 
                    request.user.student_profile.organization and
                    request.user.student_profile.organization.is_subscription_active):
                    
                    # Check if organization student is assigned to this course
                    from accounts.models import StudentCourseAssignment
                    has_assignment = StudentCourseAssignment.objects.filter(
                        student=request.user,
                        course=course,
                        organization=request.user.student_profile.organization,
                        is_active=True
                    ).exists()
                    
                    if has_assignment:
                        # Organization student with course assignment - grant access
                        return view_func(request, *args, **kwargs)
                    else:
                        # Organization student but not assigned to this course
                        messages.warning(request, 
                            f"You are not assigned to {course.title}. Please contact your administrator."
                        )
                        return redirect('student_dashboard')
                
                # Regular student - check subscription access
                has_access, reason, subscription = check_course_access(request.user, course)
                
                if not has_access:
                    if subscription:
                        if subscription.status == 'pending_payment':
                            messages.warning(request, 
                                f"Please make your monthly payment to access {course.title}. "
                            )
                        elif subscription.status == 'suspended':
                            messages.error(request, 
                                f"Your subscription to {course.title} is suspended due to overdue payments. "
                                f"Please make payment or contact support."
                            )
                        elif subscription.status == 'grace_period':
                            messages.warning(request, 
                                f"Your payment for {course.title} is overdue. "
                                f"You're in grace period. <a href='/subscriptions/payment/{subscription.id}/' class='alert-link fw-bold'>Pay now</a>"
                            )
                        else:
                            messages.warning(request, f"Access denied: {reason}")
                    else:
                        messages.info(request, 
                            f"You need to take the placement test for {course.title} first. "
                        )
                    
                    return redirect('subscriptions:dashboard')
        
        # If access is granted or user is not a student, proceed with the view
        return view_func(request, *args, **kwargs)
    
    return wrapper

def subscription_required(view_func):
    """
    Alternative decorator name for the same functionality
    """
    return check_course_access_required(view_func)

def course_access_required(course_slug_or_id):
    """
    Decorator factory that accepts a course parameter
    Usage: @course_access_required('course_slug')
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if request.user.is_authenticated and request.user.user_type == 'student':
                # Get course by slug or id
                try:
                    if isinstance(course_slug_or_id, int) or course_slug_or_id.isdigit():
                        course = Course.objects.get(id=course_slug_or_id)
                    else:
                        course = Course.objects.get(slug=course_slug_or_id)
                        
                    has_access, reason, subscription = check_course_access(request.user, course)
                    
                    if not has_access:
                        if subscription and subscription.status == 'pending_payment':
                            messages.warning(request, 
                                f"Please make payment to access {course.title}. "
                                f"<a href='/subscriptions/payment/{subscription.id}/'>Pay now</a>"
                            )
                        else:
                            messages.warning(request, f"Access denied: {reason}")
                        return redirect('subscriptions:dashboard')
                        
                except Course.DoesNotExist:
                    messages.error(request, "Course not found.")
                    return redirect('course_list')
            
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator
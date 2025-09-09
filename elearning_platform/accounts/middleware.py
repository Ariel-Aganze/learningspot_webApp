from django.shortcuts import redirect
from django.contrib import messages
from django.urls import resolve, reverse
from django.utils import timezone

from django.contrib.auth import logout
from django.contrib import messages
from django.shortcuts import redirect
from django.utils import timezone
from django.conf import settings
from datetime import timedelta
import logging
from .models import StudentProfile, Organization, StudentCourseAssignment, CourseApproval


logger = logging.getLogger(__name__)


class CourseAccessMiddleware:
    """Middleware to check if a student has access to a course based on their course period"""
    
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        # Only process if user is authenticated and is a student
        if not request.user.is_authenticated or not hasattr(request.user, 'is_student') or not request.user.is_student():
            return self.get_response(request)
        
        # Only check course access for student course dashboard and related pages
        path = request.path_info
        if '/courses/' in path and '/dashboard/' in path:
            try:
                # Get the course slug from the URL
                url_match = resolve(path)
                if 'slug' in url_match.kwargs:
                    course_slug = url_match.kwargs['slug']
                    
                    # Import models here to avoid circular imports
                    from courses.models import Course
                    from accounts.models import CoursePeriod
                    
                    # Get the course
                    course = Course.objects.get(slug=course_slug)
                    
                    # Check if there's a course period for this student and course
                    course_period = CoursePeriod.objects.filter(
                        student=request.user,
                        course=course
                    ).first()
                    
                    # If there's a course period and it's expired, redirect to dashboard
                    if course_period and course_period.is_expired():
                        messages.error(
                            request, 
                            f"Your access to {course.title} has expired on {course_period.end_date.strftime('%B %d, %Y')}. "
                            "Please contact your instructor or administrator if you need an extension."
                        )
                        return redirect('student_dashboard')
                        
            except Exception as e:
                # If any error occurs, just proceed with the request
                pass
        
        return self.get_response(request)
    
class OrganizationSubscriptionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Process request before view is called
        if request.user.is_authenticated and hasattr(request.user, 'student_profile'):
            # Check if user is a student with an organization
            profile = request.user.student_profile
            if profile.organization and not profile.organization.is_subscription_active:
                # Only block access to course content, not the entire site
                path = request.path
                # Assuming course content is under /courses/
                if path.startswith('/courses/') and not path.startswith('/courses/placement-test/'):
                    messages.warning(
                        request, 
                        "Your organization's subscription has expired. Please contact your administrator."
                    )
                    return redirect(reverse('student_dashboard'))
        
        response = self.get_response(request)
        return response
    

class SessionSecurityMiddleware:
    """
    Middleware to handle session security and automatic logout
    """
    
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Check session security before processing the request
        if request.user.is_authenticated:
            self.check_session_security(request)
        
        response = self.get_response(request)
        
        # Update session activity after processing the request
        if request.user.is_authenticated:
            self.update_session_activity(request)
        
        return response

    def check_session_security(self, request):
        """
        Check various session security conditions
        """
        # Check for inactive session timeout
        if self.is_session_expired(request):
            self.logout_user(request, 'Your session has expired due to inactivity.')
            return

        # Check for maximum session duration
        if self.is_session_too_old(request):
            self.logout_user(request, 'Your session has expired. Please log in again.')
            return

        # Check for IP address changes (optional security feature)
        if getattr(settings, 'CHECK_SESSION_IP', False):
            if self.has_ip_changed(request):
                self.logout_user(request, 'Session terminated due to security concerns.')
                return

        # Check for user agent changes (optional security feature)
        if getattr(settings, 'CHECK_SESSION_USER_AGENT', False):
            if self.has_user_agent_changed(request):
                self.logout_user(request, 'Session terminated due to security concerns.')
                return

    def is_session_expired(self, request):
        """
        Check if session has expired due to inactivity
        """
        timeout = getattr(settings, 'INACTIVE_SESSION_TIMEOUT', 3600)  # Default 1 hour
        last_activity = request.session.get('last_activity')
        
        if last_activity:
            last_activity_time = timezone.datetime.fromisoformat(last_activity)
            if timezone.is_naive(last_activity_time):
                last_activity_time = timezone.make_aware(last_activity_time)
            
            inactive_duration = timezone.now() - last_activity_time
            return inactive_duration.total_seconds() > timeout
        
        return False

    def is_session_too_old(self, request):
        """
        Check if session has exceeded maximum duration
        """
        session_start = request.session.get('session_start_time')
        if session_start:
            start_time = timezone.datetime.fromisoformat(session_start)
            if timezone.is_naive(start_time):
                start_time = timezone.make_aware(start_time)
            
            session_duration = timezone.now() - start_time
            max_duration = getattr(settings, 'SESSION_COOKIE_AGE', 7200)  # Default 2 hours
            return session_duration.total_seconds() > max_duration
        
        return False

    def has_ip_changed(self, request):
        """
        Check if the IP address has changed during the session
        """
        current_ip = self.get_client_ip(request)
        session_ip = request.session.get('session_ip')
        
        if session_ip and session_ip != current_ip:
            logger.warning(f"IP address changed for user {request.user.username}: {session_ip} -> {current_ip}")
            return True
        
        return False

    def has_user_agent_changed(self, request):
        """
        Check if the user agent has changed during the session
        """
        current_user_agent = request.META.get('HTTP_USER_AGENT', '')
        session_user_agent = request.session.get('session_user_agent')
        
        if session_user_agent and session_user_agent != current_user_agent:
            logger.warning(f"User agent changed for user {request.user.username}")
            return True
        
        return False

    def get_client_ip(self, request):
        """
        Get the real IP address of the client
        """
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            ip = x_forwarded_for.split(',')[0].strip()
        else:
            ip = request.META.get('REMOTE_ADDR')
        return ip

    def update_session_activity(self, request):
        """
        Update session activity timestamp and security information
        """
        now = timezone.now().isoformat()
        request.session['last_activity'] = now
        
        # Set session start time if not already set
        if 'session_start_time' not in request.session:
            request.session['session_start_time'] = now
        
        # Update security tracking information
        if getattr(settings, 'CHECK_SESSION_IP', False):
            request.session['session_ip'] = self.get_client_ip(request)
        
        if getattr(settings, 'CHECK_SESSION_USER_AGENT', False):
            request.session['session_user_agent'] = request.META.get('HTTP_USER_AGENT', '')

    def logout_user(self, request, message):
        """
        Logout user and add appropriate message
        """
        logger.info(f"Auto-logout user {request.user.username}: {message}")
        logout(request)
        messages.warning(request, message)


class SessionWarningMiddleware:
    """
    Middleware to add session warning information to context
    """
    
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        
        # Add session warning information for authenticated users
        if request.user.is_authenticated:
            self.add_session_warning_context(request)
        
        return response

    def add_session_warning_context(self, request):
        """
        Add session warning information to the request context
        """
        last_activity = request.session.get('last_activity')
        if last_activity:
            last_activity_time = timezone.datetime.fromisoformat(last_activity)
            if timezone.is_naive(last_activity_time):
                last_activity_time = timezone.make_aware(last_activity_time)
            
            timeout = getattr(settings, 'INACTIVE_SESSION_TIMEOUT', 3600)
            warning_time = getattr(settings, 'SESSION_WARNING_TIME', 300)
            
            time_until_logout = timeout - (timezone.now() - last_activity_time).total_seconds()
            
            # Add warning context if close to timeout
            if time_until_logout <= warning_time:
                request.session_warning = {
                    'show_warning': True,
                    'time_remaining': max(0, int(time_until_logout))
                }
            else:
                request.session_warning = {
                    'show_warning': False,
                    'time_remaining': int(time_until_logout)
                }

class OrganizationAccessMiddleware:
    """
    Middleware to handle organization student access to placement tests and courses
    """
    
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        """
        Process view to check organization student access
        """
        # Skip if user is not authenticated
        if not request.user.is_authenticated:
            return None

        # Skip for admin and teacher users
        if request.user.is_staff or request.user.user_type in ['teacher', 'admin']:
            return None

        # Check if this is a placement test or course access request
        if self.is_placement_test_request(request) or self.is_course_access_request(request):
            return self.check_organization_access(request, view_kwargs)

        return None

    def is_placement_test_request(self, request):
        """Check if the request is for placement test access"""
        placement_test_paths = [
            'take_placement_test',
            'placement_test_detail',
            'quiz_attempt',
        ]
        return any(path in request.resolver_match.url_name for path in placement_test_paths if request.resolver_match)

    def is_course_access_request(self, request):
        """Check if the request is for course content access"""
        course_access_paths = [
            'course_detail',
            'course_materials',
            'student_assignments',
            'assignment_detail',
        ]
        return any(path in request.resolver_match.url_name for path in course_access_paths if request.resolver_match)

    def check_organization_access(self, request, view_kwargs):
        """Check if organization student has proper access"""
        try:
            student_profile = request.user.student_profile
            
            # If student is not part of an organization, use normal payment flow
            if not student_profile.organization:
                return None

            organization = student_profile.organization

            # Check if organization subscription is active
            if not organization.is_subscription_active:
                messages.error(
                    request, 
                    "Your organization's subscription has expired. Please contact your administrator."
                )
                return redirect('student_dashboard')

            # For placement test access
            if self.is_placement_test_request(request):
                return self.handle_placement_test_access(request, student_profile)

            # For course access
            if self.is_course_access_request(request):
                return self.handle_course_access(request, student_profile, view_kwargs)

        except StudentProfile.DoesNotExist:
            # User doesn't have a student profile, proceed normally
            return None

        return None

    def handle_placement_test_access(self, request, student_profile):
        """Handle placement test access for organization students"""
        if not student_profile.has_free_access:
            messages.error(request, "You don't have access to placement tests. Please contact your administrator.")
            return redirect('student_dashboard')

        # Ensure placement test approval exists
        approval, created = CourseApproval.objects.get_or_create(
            student=request.user,
            course=None,  # Placement test
            defaults={
                'is_placement_test_paid': True,
                'approved_by': None,
                'payment_amount': 0.00,
                'payment_reference': f'ORG_{student_profile.organization.id}_PLACEMENT_FREE',
                'is_organization_student': True
            }
        )

        return None  # Allow access

    def handle_course_access(self, request, student_profile, view_kwargs):
        """Handle course access for organization students"""
        # Get course from view kwargs
        course_id = view_kwargs.get('course_id')
        course_slug = view_kwargs.get('slug')
        
        if not (course_id or course_slug):
            return None

        # Get the course
        from courses.models import Course
        try:
            if course_id:
                course = Course.objects.get(id=course_id)
            else:
                course = Course.objects.get(slug=course_slug)
        except Course.DoesNotExist:
            return None

        # Check if student is assigned to this course through organization
        if not StudentCourseAssignment.objects.filter(
            student=request.user,
            course=course,
            organization=student_profile.organization,
            is_active=True
        ).exists():
            messages.error(
                request, 
                f"You are not assigned to the course '{course.title}'. Please contact your administrator."
            )
            return redirect('student_dashboard')

        # Ensure course approval exists for free access
        approval, created = CourseApproval.objects.get_or_create(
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

        return None 
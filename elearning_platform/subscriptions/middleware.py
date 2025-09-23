from django.shortcuts import redirect
from django.contrib import messages
from django.urls import reverse
from .models import MonthlySubscription

class SubscriptionAccessMiddleware:
    """Middleware to check subscription access for course content"""
    
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        # Check subscription access for certain URLs
        if (request.user.is_authenticated and 
            request.user.user_type == 'student' and 
            self.requires_subscription_check(request.path)):
            
            # Extract course info from URL or session
            course_id = self.extract_course_id(request)
            
            if course_id:
                subscription = MonthlySubscription.objects.filter(
                    student=request.user,
                    course_id=course_id
                ).first()
                
                if subscription and not subscription.has_access():
                    messages.warning(request, 
                        f"Your subscription to {subscription.course.title} is {subscription.get_status_display()}. "
                        f"Please update your payment to continue accessing course content."
                    )
                    return redirect('subscriptions:dashboard')
        
        response = self.get_response(request)
        return response
    
    def requires_subscription_check(self, path):
        """Check if the path requires subscription verification"""
        protected_paths = [
            '/courses/dashboard/',
            '/courses/material/',
            '/assignments/',
            '/quizzes/',
        ]
        return any(path.startswith(protected_path) for protected_path in protected_paths)
    
    def extract_course_id(self, request):
        """Extract course ID from request"""
        # This is a simplified version - you'll need to adapt based on your URL structure
        try:
            if 'course_id' in request.GET:
                return request.GET['course_id']
            elif hasattr(request, 'resolver_match') and request.resolver_match:
                kwargs = request.resolver_match.kwargs
                if 'course_id' in kwargs:
                    return kwargs['course_id']
        except:
            pass
        return None
from .models import MonthlySubscription, MonthlyPayment
from django.utils import timezone

def subscription_context(request):
    """Add subscription-related context to all templates"""
    context = {}
    
    if request.user.is_authenticated:
        if request.user.user_type == 'student' and not request.user.is_staff:
            # Student context
            context['student_has_subscriptions'] = MonthlySubscription.objects.filter(
                student=request.user
            ).exists()
            
            # Count overdue payments
            today = timezone.now().date()
            context['student_overdue_count'] = MonthlyPayment.objects.filter(
                subscription__student=request.user,
                status='pending',
                due_date__lt=today
            ).count()
            
        elif hasattr(request.user, 'is_staff') and request.user.is_staff:
            # Admin context
            context['admin_pending_payments'] = MonthlyPayment.objects.filter(
                status='pending'
            ).count()
            
            context['admin_grace_period_count'] = MonthlySubscription.objects.filter(
                status='grace_period'
            ).count()
    
    return context

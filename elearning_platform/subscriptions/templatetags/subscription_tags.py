from django import template
from django.utils import timezone
from datetime import timedelta
from ..models import MonthlySubscription, MonthlyPayment
from django.db import models

register = template.Library()

@register.filter
def subscription_status_badge(status):
    """Return Bootstrap badge class for subscription status"""
    status_classes = {
        'active': 'bg-success',
        'suspended': 'bg-danger',
        'cancelled': 'bg-secondary',
        'pending_payment': 'bg-warning',
        'grace_period': 'bg-warning',
    }
    return status_classes.get(status, 'bg-secondary')

@register.filter
def payment_status_badge(status):
    """Return Bootstrap badge class for payment status"""
    status_classes = {
        'pending': 'bg-warning',
        'verified': 'bg-success',
        'rejected': 'bg-danger',
        'refunded': 'bg-info',
    }
    return status_classes.get(status, 'bg-secondary')

@register.filter
def days_until_due(due_date):
    """Calculate days until due date"""
    if not due_date:
        return None
    
    today = timezone.now().date()
    delta = due_date - today
    return delta.days

@register.filter
def is_overdue(due_date):
    """Check if a date is overdue"""
    if not due_date:
        return False
    
    today = timezone.now().date()
    return today > due_date

@register.filter
def format_month_year(date):
    """Format date as 'Month YYYY'"""
    if not date:
        return ''
    
    return date.strftime('%B %Y')

@register.filter
def subscription_access_status(subscription):
    """Return human-readable access status"""
    if subscription.status == 'active':
        return 'Full Access'
    elif subscription.status == 'grace_period':
        days_left = subscription.days_left_in_grace()
        return f'Grace Period ({days_left} days left)'
    elif subscription.status == 'suspended':
        return 'Access Suspended'
    elif subscription.status == 'pending_payment':
        if subscription.is_payment_overdue():
            return f'Payment Overdue ({subscription.days_overdue()} days)'
        else:
            return 'Payment Pending'
    else:
        return subscription.get_status_display()

@register.inclusion_tag('subscriptions/tags/payment_status_icon.html')
def payment_status_icon(payment):
    """Render payment status icon"""
    return {'payment': payment}

@register.inclusion_tag('subscriptions/tags/subscription_progress.html')
def subscription_progress_bar(subscription):
    """Render subscription billing cycle progress"""
    return {'subscription': subscription}

@register.simple_tag
def get_monthly_revenue(year, month):
    """Get monthly revenue for a specific month"""
    try:
        from datetime import date
        target_month = date(year, month, 1)
        
        revenue = MonthlyPayment.objects.filter(
            payment_month=target_month,
            status='verified'
        ).aggregate(total=models.Sum('amount_paid'))['total'] or 0
        
        return revenue
    except:
        return 0

@register.simple_tag
def get_overdue_count_for_user(user):
    """Get count of overdue payments for a user"""
    if user.user_type != 'student':
        return 0
    
    today = timezone.now().date()
    return MonthlyPayment.objects.filter(
        subscription__student=user,
        status='pending',
        due_date__lt=today
    ).count()

@register.simple_tag
def get_grace_period_subscriptions_count():
    """Get count of subscriptions in grace period"""
    return MonthlySubscription.objects.filter(
        status='grace_period'
    ).count()
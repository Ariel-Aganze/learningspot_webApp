# Create/Update this file: accounts/templatetags/subscription_filters.py

from django import template
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from datetime import timedelta

register = template.Library()

@register.simple_tag
def get_overdue_count_for_user(user):
    """Get the count of overdue payments/subscriptions for a specific user."""
    try:
        from accounts.models import CoursePeriod
        
        today = timezone.now().date()
        overdue_periods = CoursePeriod.objects.filter(
            student=user,
            end_date__lt=today
        )
        
        return overdue_periods.count()
    except Exception:
        return 0

@register.filter
def payment_status_badge(status):
    """Return Bootstrap badge HTML for payment status"""
    if not status:
        status = 'unknown'
        
    status_classes = {
        'pending': 'badge bg-warning text-dark',
        'verified': 'badge bg-success',
        'rejected': 'badge bg-danger',
        'approved': 'badge bg-success',
        'failed': 'badge bg-danger',
        'unknown': 'badge bg-secondary',
    }
    
    status_text = {
        'pending': 'Pending',
        'verified': 'Verified',
        'rejected': 'Rejected',
        'approved': 'Approved',
        'failed': 'Failed',
        'unknown': 'Unknown',
    }
    
    css_class = status_classes.get(status, 'badge bg-secondary')
    text = status_text.get(status, status.title() if status else 'Unknown')
    
    return mark_safe(f'<span class="{css_class}">{text}</span>')

@register.filter
def subscription_status_badge(status):
    """Return Bootstrap badge HTML for subscription status"""
    if not status:
        status = 'unknown'
        
    status_classes = {
        'active': 'badge bg-success',
        'inactive': 'badge bg-secondary',
        'suspended': 'badge bg-warning text-dark',
        'cancelled': 'badge bg-danger',
        'expired': 'badge bg-danger',
        'pending': 'badge bg-warning text-dark',
        'grace_period': 'badge bg-warning text-dark',
        'pending_payment': 'badge bg-warning text-dark',
        'unknown': 'badge bg-secondary',
    }
    
    status_text = {
        'active': 'Active',
        'inactive': 'Inactive',
        'suspended': 'Suspended',
        'cancelled': 'Cancelled',
        'expired': 'Expired',
        'pending': 'Pending',
        'grace_period': 'Grace Period',
        'pending_payment': 'Payment Due',
        'unknown': 'Unknown',
    }
    
    css_class = status_classes.get(status, 'badge bg-secondary')
    text = status_text.get(status, status.title() if status else 'Unknown')
    
    return mark_safe(f'<span class="{css_class}">{text}</span>')

@register.filter
def course_level_badge(level):
    """Return Bootstrap badge HTML for course proficiency level"""
    if not level:
        level = 'not_set'
        
    level_classes = {
        'beginner': 'badge bg-info',
        'intermediate': 'badge bg-primary',
        'advanced': 'badge bg-success',
        'not_set': 'badge bg-secondary',
    }
    
    level_text = {
        'beginner': 'Beginner',
        'intermediate': 'Intermediate', 
        'advanced': 'Advanced',
        'not_set': 'Not Set',
    }
    
    css_class = level_classes.get(level, 'badge bg-secondary')
    text = level_text.get(level, level.title() if level else 'Not Set')
    
    return mark_safe(f'<span class="{css_class}">{text}</span>')

@register.filter
def currency_format(value):
    """Format currency values"""
    try:
        if value is None:
            return "RWF 0.00"
        return f"RWF {float(value):,.2f}"
    except (ValueError, TypeError):
        return "RWF 0.00"

@register.filter
def has_active_subscription(user):
    """Check if user has any active subscriptions."""
    try:
        from accounts.models import CoursePeriod
        
        today = timezone.now().date()
        active_periods = CoursePeriod.objects.filter(
            student=user,
            start_date__lte=today,
            end_date__gte=today
        )
        
        return active_periods.exists()
    except Exception:
        return False

@register.filter
def days_until_expiry(date_obj):
    """Calculate days until date expires"""
    try:
        if hasattr(date_obj, 'end_date'):
            date_to_check = date_obj.end_date
        else:
            date_to_check = date_obj
            
        if date_to_check:
            today = timezone.now().date()
            if hasattr(date_to_check, 'date'):
                date_to_check = date_to_check.date()
            delta = date_to_check - today
            return max(0, delta.days)
        return 0
    except Exception:
        return 0

@register.filter
def divide_by(value, arg):
    """Divides the value by the argument."""
    try:
        return int(value) // int(arg)
    except (ValueError, ZeroDivisionError):
        return 0

@register.filter
def divide_by_ceil(value, arg):
    """Divides the value by the argument and returns the ceiling."""
    try:
        import math
        return math.ceil(int(value) / int(arg))
    except (ValueError, ZeroDivisionError):
        return 0

@register.filter
def multiply_by(value, arg):
    """Multiplies the value by the argument."""
    try:
        return float(value) * float(arg)
    except (ValueError, TypeError):
        return 0

@register.filter
def percentage(value, total):
    """Calculates percentage of value from total."""
    try:
        if float(total) == 0:
            return 0
        result = (float(value) / float(total)) * 100
        return round(result, 1)
    except (ValueError, TypeError):
        return 0

@register.filter
def subtract(value, arg):
    """Subtracts the argument from the value."""
    try:
        return float(value) - float(arg)
    except (ValueError, TypeError):
        return 0

@register.filter
def add_days(date, days):
    """Add days to a date"""
    try:
        return date + timedelta(days=int(days))
    except (ValueError, TypeError, AttributeError):
        return date

@register.simple_tag
def subscription_progress_bar(current, total):
    """Generate a progress bar for subscription metrics"""
    try:
        if total == 0:
            percentage = 0
        else:
            percentage = (current / total) * 100
        
        return mark_safe(
            f'<div class="progress" style="height: 6px;">'
            f'<div class="progress-bar" role="progressbar" style="width: {percentage}%" '
            f'aria-valuenow="{current}" aria-valuemin="0" aria-valuemax="{total}"></div>'
            f'</div>'
        )
    except Exception:
        return ''

@register.filter
def get_month_name(date):
    """Get month name from date"""
    try:
        return date.strftime('%B %Y')
    except Exception:
        return ''

@register.filter
def time_ago(date):
    """Return human-readable time ago"""
    try:
        now = timezone.now()
        if timezone.is_naive(date):
            date = timezone.make_aware(date)
        
        delta = now - date
        
        if delta.days > 0:
            return f"{delta.days} day{'s' if delta.days != 1 else ''} ago"
        elif delta.seconds > 3600:
            hours = delta.seconds // 3600
            return f"{hours} hour{'s' if hours != 1 else ''} ago"
        elif delta.seconds > 60:
            minutes = delta.seconds // 60
            return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
        else:
            return "Just now"
    except Exception:
        return ""

@register.simple_tag
def get_subscription_alert_class(subscription):
    """Get CSS class for subscription alerts based on status"""
    try:
        if hasattr(subscription, 'is_expired') and subscription.is_expired():
            return 'alert-danger'
        elif hasattr(subscription, 'is_ending_soon') and subscription.is_ending_soon():
            return 'alert-warning'
        elif hasattr(subscription, 'is_active') and subscription.is_active():
            return 'alert-success'
        else:
            return 'alert-secondary'
    except Exception:
        return 'alert-secondary'

# Additional helper filters
@register.filter
def get_item(dictionary, key):
    """Gets an item from a dictionary safely."""
    try:
        return dictionary.get(key) if dictionary else None
    except (AttributeError, TypeError):
        return None

@register.filter
def format_date(date):
    """Format date safely"""
    try:
        if date:
            return date.strftime('%B %d, %Y')
        return 'Not set'
    except Exception:
        return 'Invalid date'

@register.filter 
def format_datetime(datetime_obj):
    """Format datetime safely"""
    try:
        if datetime_obj:
            return datetime_obj.strftime('%B %d, %Y at %I:%M %p')
        return 'Not set'
    except Exception:
        return 'Invalid datetime'

@register.filter
def truncate_text(text, length):
    """Truncate text to specified length"""
    try:
        if len(text) > length:
            return text[:length] + '...'
        return text
    except (TypeError, AttributeError):
        return str(text) if text else ''

@register.filter
def default_if_none(value, default):
    """Return default if value is None"""
    return default if value is None else value
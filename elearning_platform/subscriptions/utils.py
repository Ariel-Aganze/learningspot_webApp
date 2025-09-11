# subscriptions/utils.py

from django.utils import timezone
from datetime import timedelta
from django.db.models import Q
from .models import MonthlySubscription, MonthlyPayment, SubscriptionSettings

def create_subscription_after_placement_test(student, course, proficiency_level):
    """
    Create a monthly subscription after student completes placement test
    
    Args:
        student (User): The student
        course (Course): The course
        proficiency_level (str): beginner/intermediate/advanced
        
    Returns:
        MonthlySubscription: Created subscription
    """
    # Get price from course level
    try:
        from courses.models import CourseLevel
        course_level = CourseLevel.objects.get(course=course, level=proficiency_level)
        monthly_price = course_level.price
    except CourseLevel.DoesNotExist:
        # Fallback to default price or raise error
        raise ValueError(f"No price set for {proficiency_level} level in {course.title}")
    
    # Get default grace period
    settings = SubscriptionSettings.get_settings()
    
    # Create subscription
    subscription = MonthlySubscription.objects.create(
        student=student,
        course=course,
        proficiency_level=proficiency_level,
        monthly_price=monthly_price,
        subscription_start_date=timezone.now().date(),
        next_billing_date=timezone.now().date() + timedelta(days=30),  # 30 days to make first payment
        grace_period_days=settings.default_grace_period_days,
        status='pending_payment'
    )
    
    return subscription

def create_monthly_payment(subscription, payment_month=None):
    """
    Create a monthly payment for a subscription
    
    Args:
        subscription (MonthlySubscription): The subscription
        payment_month (date, optional): Month to create payment for
        
    Returns:
        MonthlyPayment: Created payment
    """
    if not payment_month:
        payment_month = timezone.now().date().replace(day=1)
    
    # Check if payment already exists for this month
    existing_payment = MonthlyPayment.objects.filter(
        subscription=subscription,
        payment_month=payment_month
    ).first()
    
    if existing_payment:
        return existing_payment
    
    # Create new payment
    payment = MonthlyPayment.objects.create(
        subscription=subscription,
        payment_month=payment_month,
        amount_due=subscription.monthly_price,
        amount_paid=0,  # Will be updated when student submits payment
        due_date=subscription.next_billing_date
    )
    
    return payment

def check_overdue_subscriptions():
    """
    Check for overdue subscriptions and update their status
    
    Returns:
        dict: Summary of actions taken
    """
    today = timezone.now().date()
    results = {
        'grace_periods_started': 0,
        'suspensions': 0,
        'errors': []
    }
    
    # Find subscriptions that are overdue
    overdue_subscriptions = MonthlySubscription.objects.filter(
        next_billing_date__lt=today,
        status='pending_payment'
    )
    
    for subscription in overdue_subscriptions:
        try:
            # Start grace period
            subscription.start_grace_period()
            results['grace_periods_started'] += 1
        except Exception as e:
            results['errors'].append(f"Error with {subscription}: {str(e)}")
    
    # Find subscriptions that should be suspended (grace period exceeded)
    grace_period_subscriptions = MonthlySubscription.objects.filter(
        status='grace_period'
    )
    
    for subscription in grace_period_subscriptions:
        try:
            if subscription.should_be_suspended():
                subscription.suspend_subscription()
                results['suspensions'] += 1
        except Exception as e:
            results['errors'].append(f"Error suspending {subscription}: {str(e)}")
    
    return results

def update_subscription_level(subscription, new_level):
    """
    Update subscription proficiency level and price
    
    Args:
        subscription (MonthlySubscription): The subscription to update
        new_level (str): New proficiency level
        
    Returns:
        bool: True if updated successfully, False otherwise
    """
    if new_level == subscription.proficiency_level:
        return False
    
    try:
        from courses.models import CourseLevel
        course_level = CourseLevel.objects.get(
            course=subscription.course,
            level=new_level
        )
        
        old_level = subscription.proficiency_level
        subscription.previous_level = old_level
        subscription.proficiency_level = new_level
        subscription.monthly_price = course_level.price
        subscription.level_changed_at = timezone.now()
        subscription.save()
        
        return True
        
    except CourseLevel.DoesNotExist:
        return False

def get_subscription_stats():
    """
    Get subscription statistics for admin dashboard
    
    Returns:
        dict: Subscription statistics
    """
    from django.db.models import Sum, Count
    
    stats = {
        'total_subscriptions': MonthlySubscription.objects.count(),
        'active_subscriptions': MonthlySubscription.objects.filter(
            status__in=['active', 'grace_period']
        ).count(),
        'suspended_subscriptions': MonthlySubscription.objects.filter(
            status='suspended'
        ).count(),
        'pending_payments': MonthlyPayment.objects.filter(
            status='pending'
        ).count(),
        'monthly_revenue': MonthlyPayment.objects.filter(
            payment_month=timezone.now().date().replace(day=1),
            status='verified'
        ).aggregate(total=Sum('amount_paid'))['total'] or 0,
    }
    
    return stats

def process_bulk_subscription_action(subscription_ids, action, **kwargs):
    """
    Process bulk actions on subscriptions
    
    Args:
        subscription_ids (list): List of subscription IDs
        action (str): Action to perform
        **kwargs: Additional arguments
        
    Returns:
        dict: Results of bulk action
    """
    subscriptions = MonthlySubscription.objects.filter(id__in=subscription_ids)
    results = {'success': 0, 'errors': []}
    
    for subscription in subscriptions:
        try:
            if action == 'suspend':
                subscription.suspend_subscription()
                results['success'] += 1
                
            elif action == 'reactivate':
                subscription.reactivate_subscription()
                results['success'] += 1
                
            elif action == 'start_grace':
                subscription.start_grace_period()
                results['success'] += 1
                
            elif action == 'update_grace_period':
                grace_days = kwargs.get('grace_period_days')
                if grace_days:
                    subscription.grace_period_days = grace_days
                    subscription.save()
                    results['success'] += 1
                    
        except Exception as e:
            results['errors'].append(f"Error with {subscription}: {str(e)}")
    
    return results
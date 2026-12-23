# subscriptions/utils.py
from django.utils import timezone
from datetime import timedelta
from django.db.models import Q
from .models import MonthlySubscription, MonthlyPayment, SubscriptionSettings

import logging

logger = logging.getLogger(__name__)

def create_subscription_after_placement_test(student, course, proficiency_level):
    """
    Create a monthly subscription after student completes placement test
    
    Args:
        student (User): The student
        course (Course): The course
        proficiency_level (str): beginner/intermediate/advanced
        
    Returns:
        MonthlySubscription: Created subscription or existing one
    """
    # Check if subscription already exists
    existing_subscription = MonthlySubscription.objects.filter(
        student=student,
        course=course
    ).first()
    
    if existing_subscription:
        # Update existing subscription level if different
        if existing_subscription.proficiency_level != proficiency_level:
            existing_subscription.update_level_and_price(proficiency_level)
            logger.info(f"Updated subscription level to {proficiency_level} for {student.username}")
        return existing_subscription
    
    # Check if student belongs to an organization
    is_organization_student = False
    organization = None
    
    profile = getattr(student, 'student_profile', None)
    if profile and profile.organization:
        org = profile.organization
        if profile.has_active_training:
            is_organization_student = True
            organization = org
    
    # Get price from settings
    from .models import get_effective_subscription_settings
    effective_settings = get_effective_subscription_settings(course)
    monthly_price = effective_settings.get_price_for_level(proficiency_level)
    
    # Get global settings for grace period
    settings = SubscriptionSettings.get_settings()
    
    # Set initial status: nothing to pay for organization students or
    # courses without a monthly fee.
    if not course.charge_monthly_fee:
        monthly_price = 0
    initial_status = 'active' if (is_organization_student or not course.charge_monthly_fee) else 'pending_payment'
    
    # Create subscription
    subscription = MonthlySubscription.objects.create(
        student=student,
        course=course,
        proficiency_level=proficiency_level,
        monthly_price=monthly_price,
        subscription_start_date=timezone.now().date(),
        next_billing_date=timezone.now().date() + timedelta(days=30),
        grace_period_days=getattr(settings, 'default_grace_period_days', 7),
        status=initial_status,
        is_organization_student=is_organization_student,
        organization=organization
    )
    
    logger.info(f"Created subscription for {student.username} - {proficiency_level} level - Status: {initial_status}")
    return subscription

def create_monthly_payment(subscription, payment_month=None):
    """
    Create a monthly payment for a subscription
    Only for non-organization students
    
    Args:
        subscription (MonthlySubscription): The subscription
        payment_month (date, optional): Month to create payment for
        
    Returns:
        MonthlyPayment: Created or existing payment, or None if organization student
    """
    # Don't create payments for organization students
    if subscription.is_organization_student:
        return None
    
    if not payment_month:
        payment_month = timezone.now().date().replace(day=1)
    
    # Check if payment already exists for this month
    existing_payment = MonthlyPayment.objects.filter(
        subscription=subscription,
        payment_month=payment_month
    ).first()
    
    if existing_payment:
        return existing_payment
    
    # Calculate due date (30 days from payment month start)
    due_date = payment_month + timedelta(days=30)
    
    # Create new payment
    payment = MonthlyPayment.objects.create(
        subscription=subscription,
        payment_month=payment_month,
        amount_due=subscription.monthly_price,
        amount_paid=0,  # Will be set when student submits payment
        due_date=due_date,
        status='pending'
    )
    
    logger.info(f"Created monthly payment for {subscription.student.username} - {payment_month.strftime('%B %Y')}")
    return payment

def check_overdue_subscriptions():
    """
    Check for overdue subscriptions and update their status
    Only affects non-organization students
    """
    today = timezone.now().date()
    settings = SubscriptionSettings.get_settings()
    
    # Get subscriptions that are overdue (excluding organization students)
    overdue_subscriptions = MonthlySubscription.objects.filter(
        next_billing_date__lt=today,
        status='pending_payment',
        is_organization_student=False,
        course__charge_monthly_fee=True,
    )
    
    updated_count = 0
    
    for subscription in overdue_subscriptions:
        days_overdue = (today - subscription.next_billing_date).days
        
        if days_overdue <= settings.default_grace_period_days:
            # Move to grace period
            subscription.start_grace_period()
            updated_count += 1
            logger.info(f"Started grace period for {subscription.student.username}")
            
        elif settings.auto_suspend_after_grace:
            # Suspend after grace period
            subscription.suspend_subscription()
            updated_count += 1
            logger.info(f"Suspended subscription for {subscription.student.username}")
    
    return updated_count

def check_course_access(student, course):
    """
    Check if student has access to course content
    
    Args:
        student (User): The student
        course (Course): The course
        
    Returns:
        tuple: (has_access: bool, reason: str, subscription: MonthlySubscription or None)
    """
    try:
        subscription = MonthlySubscription.objects.get(
            student=student,
            course=course
        )
        
        if subscription.has_access():
            if subscription.is_organization_student:
                return True, "Organization student - free access", subscription
            else:
                return True, f"Active subscription - {subscription.get_status_display()}", subscription
        else:
            return False, f"No access - {subscription.get_status_display()}", subscription
            
    except MonthlySubscription.DoesNotExist:
        return False, "No subscription found", None

def get_student_payment_status(student, course=None):
    """
    Get comprehensive payment status for a student
    
    Args:
        student (User): The student
        course (Course, optional): Specific course or all courses
        
    Returns:
        dict: Payment status information
    """
    if course:
        subscriptions = MonthlySubscription.objects.filter(
            student=student,
            course=course
        )
    else:
        subscriptions = MonthlySubscription.objects.filter(
            student=student
        )
    
    # Get overdue payments
    overdue_payments = MonthlyPayment.objects.filter(
        subscription__student=student,
        status='pending',
        due_date__lt=timezone.now().date()
    )
    
    # Get pending payments
    pending_payments = MonthlyPayment.objects.filter(
        subscription__student=student,
        status='pending'
    )
    
    # Calculate totals
    from django.db.models import Sum
    total_overdue = overdue_payments.aggregate(total=Sum('amount_due'))['total'] or 0
    total_pending = pending_payments.aggregate(total=Sum('amount_due'))['total'] or 0
    
    active_subscriptions = subscriptions.filter(status__in=['active', 'grace_period']).count()
    organization_subscriptions = subscriptions.filter(is_organization_student=True).count()
    
    return {
        'total_subscriptions': subscriptions.count(),
        'active_subscriptions': active_subscriptions,
        'organization_subscriptions': organization_subscriptions,
        'overdue_count': overdue_payments.count(),
        'pending_count': pending_payments.count(),
        'total_overdue_amount': total_overdue,
        'total_pending_amount': total_pending,
        'requires_payment': subscriptions.filter(
            is_organization_student=False,
            status__in=['pending_payment', 'grace_period']
        ).exists()
    }

def get_subscription_statistics():
    """
    Get subscription statistics for admin dashboard
    """
    from django.db.models import Sum, Count
    
    today = timezone.now().date()
    current_month = today.replace(day=1)
    
    total_subscriptions = MonthlySubscription.objects.count()
    active_subscriptions = MonthlySubscription.objects.filter(
        status__in=['active', 'grace_period']
    ).count()
    organization_subscriptions = MonthlySubscription.objects.filter(
        is_organization_student=True
    ).count()
    paying_subscriptions = MonthlySubscription.objects.filter(
        is_organization_student=False
    ).count()
    
    # Revenue statistics (only from paying students)
    monthly_revenue = MonthlyPayment.objects.filter(
        payment_month=current_month,
        status='verified',
        subscription__is_organization_student=False
    ).aggregate(total=Sum('amount_paid'))['total'] or 0
    
    # Pending payments (only from paying students)
    pending_payments = MonthlyPayment.objects.filter(
        status='pending',
        subscription__is_organization_student=False
    ).count()
    
    # Overdue subscriptions (only paying students)
    overdue_subscriptions = MonthlySubscription.objects.filter(
        next_billing_date__lt=today,
        status__in=['pending_payment', 'grace_period'],
        is_organization_student=False
    ).count()
    
    return {
        'total_subscriptions': total_subscriptions,
        'active_subscriptions': active_subscriptions,
        'organization_subscriptions': organization_subscriptions,
        'paying_subscriptions': paying_subscriptions,
        'monthly_revenue': monthly_revenue,
        'pending_payments': pending_payments,
        'overdue_subscriptions': overdue_subscriptions,
    }

def send_payment_reminder(subscription, reminder_type):
    """
    Send payment reminder to student
    Only for non-organization students
    """
    # Don't send reminders to organization students or for free courses
    if not subscription.requires_payment():
        return False
    
    try:
        from django.core.mail import send_mail
        from django.conf import settings
        from django.template.loader import render_to_string
        
        # Create reminder record
        from .models import PaymentReminder
        reminder = PaymentReminder.objects.create(
            subscription=subscription,
            reminder_type=reminder_type
        )
        
        # Prepare email context
        context = {
            'student': subscription.student,
            'subscription': subscription,
            'course': subscription.course,
            'amount': subscription.monthly_price,
            'due_date': subscription.next_billing_date,
            'days_overdue': subscription.days_overdue() if subscription.is_overdue() else 0,
            'payment_url': f"{getattr(settings, 'SITE_URL', '')}/subscriptions/payment/{subscription.id}/",
        }
        
        # Set subject based on reminder type
        subjects = {
            'before_due': f'Payment Reminder - {subscription.course.title}',
            'overdue': f'Overdue Payment - {subscription.course.title}',
            'final_notice': f'Final Notice - {subscription.course.title}',
            'manual': f'Payment Reminder - {subscription.course.title}'
        }
        
        subject = subjects.get(reminder_type, 'Payment Reminder')
        reminder.subject = subject
        
        # Send email if email settings are configured
        if hasattr(settings, 'EMAIL_HOST') and settings.EMAIL_HOST:
            try:
                # Simple email for now - you can create HTML templates later
                message = f"""
Dear {subscription.student.get_full_name()},

This is a reminder about your monthly payment for {subscription.course.title}.

Amount Due: RWF {subscription.monthly_price:,.0f}
Due Date: {subscription.next_billing_date.strftime('%B %d, %Y')}
Level: {subscription.proficiency_level.title()}

Please make your payment using MTN Mobile Money and upload the proof at:
{context['payment_url']}

Thank you!
"""
                
                send_mail(
                    subject=subject,
                    message=message,
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[subscription.student.email],
                    fail_silently=False
                )
                
                reminder.email_sent = True
                reminder.email_sent_at = timezone.now()
                
            except Exception as e:
                logger.error(f"Failed to send email reminder: {e}")
                reminder.email_sent = False
        
        reminder.save()
        return True
        
    except Exception as e:
        logger.error(f"Failed to create payment reminder: {e}")
        return False
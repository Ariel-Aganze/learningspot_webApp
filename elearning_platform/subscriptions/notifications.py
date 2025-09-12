import logging
from django.template.loader import render_to_string
from django.core.mail import send_mail
from django.conf import settings
from django.utils import timezone
from .models import PaymentReminder

logger = logging.getLogger(__name__)


def send_payment_reminder(subscription, reminder_type):
    """Send payment reminder email to student using existing HTML templates"""
    
    # Don't send reminders to organization students
    if subscription.is_organization_student:
        print(f"Skipping reminder for organization student: {subscription.student.email}")
        return False
    
    # Calculate days for context
    today = timezone.now().date()
    if subscription.next_billing_date:
        days_until_due = (subscription.next_billing_date - today).days
        days_overdue = max(0, (today - subscription.next_billing_date).days)
    else:
        days_until_due = 0
        days_overdue = 0
    
    context = {
        'student': subscription.student,
        'subscription': subscription,
        'course': subscription.course,
        'amount': subscription.monthly_price,
        'due_date': subscription.next_billing_date,
        'payment_url': f"{settings.SITE_URL}/subscriptions/payment/{subscription.id}/",
        'dashboard_url': f"{settings.SITE_URL}/subscriptions/dashboard/",
        'days_until_due': days_until_due,
        'days_overdue': days_overdue,
    }
    
    # Set template and subject based on reminder type
    if reminder_type == 'upcoming':
        subject = f"Payment Due Soon - {subscription.course.title}"
        template = 'subscriptions/emails/upcoming_payment_reminder.html'
    elif reminder_type == 'due_today':
        subject = f"Payment Due Today - {subscription.course.title}"
        template = 'subscriptions/emails/upcoming_payment_reminder.html'  # Use same template
    else:
        subject = f"Payment Reminder - {subscription.course.title}"
        template = 'subscriptions/emails/upcoming_payment_reminder.html'  # Use same template

    try:
        print(f"Attempting to send email to: {subscription.student.email}")
        print(f"Using template: {template}")
        print(f"Context data: {context}")
        
        # Render email content (HTML only)
        html_message = render_to_string(template, context)
        
        # Create simple plain text from HTML (fallback)
        from django.utils.html import strip_tags
        plain_message = strip_tags(html_message)
        
        # Send email
        send_mail(
            subject=subject,
            message=plain_message,  # Plain text version
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[subscription.student.email],
            html_message=html_message,  # HTML version
            fail_silently=False
        )
        
        # Create reminder record
        try:
            PaymentReminder.objects.create(
                subscription=subscription,
                reminder_type=reminder_type,
                subject=subject,
                email_sent=True,
                email_sent_at=timezone.now()
            )
        except Exception as db_error:
            print(f"Failed to create reminder record: {db_error}")
        
        print(f"Successfully sent payment reminder to: {subscription.student.email}")
        return True
        
    except Exception as e:
        error_msg = f"Failed to send payment reminder to {subscription.student.email}: {str(e)}"
        print(error_msg)
        
        # Create failed reminder record
        try:
            PaymentReminder.objects.create(
                subscription=subscription,
                reminder_type=reminder_type,
                subject=f"FAILED: {subject}",
                email_sent=False
            )
        except:
            pass
            
        return False

def send_overdue_notice(subscription, days_overdue, is_final=False):
    """Send overdue payment notice"""
    
    context = {
        'student': subscription.student,
        'subscription': subscription,
        'course': subscription.course,
        'amount': subscription.monthly_price,
        'days_overdue': days_overdue,
        'grace_period_days': subscription.grace_period_days,
        'days_left_in_grace': subscription.days_left_in_grace(),
        'payment_url': f"{settings.SITE_URL}/subscriptions/payment/{subscription.id}/",
        'is_final': is_final,
    }
    
    if is_final:
        subject = f"FINAL NOTICE - Payment Overdue - {subscription.course.title}"
        template = 'subscriptions/emails/final_overdue_notice.html'
    else:
        subject = f"Payment Overdue - {subscription.course.title}"
        template = 'subscriptions/emails/overdue_notice.html'
    
    # Render and send email
    html_message = render_to_string(template, context)
    plain_message = render_to_string(template.replace('.html', '.txt'), context)
    
    try:
        send_mail(
            subject=subject,
            message=plain_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[subscription.student.email],
            html_message=html_message,
            fail_silently=False
        )
        return True
    except Exception as e:
        print(f"Failed to send overdue notice: {e}")
        return False

def send_grace_period_notice(subscription):
    """Send notice that grace period has started"""
    
    context = {
        'student': subscription.student,
        'subscription': subscription,
        'course': subscription.course,
        'amount': subscription.monthly_price,
        'grace_period_days': subscription.grace_period_days,
        'payment_url': f"{settings.SITE_URL}/subscriptions/payment/{subscription.id}/",
    }
    
    subject = f"Grace Period Started - {subscription.course.title}"
    template = 'subscriptions/emails/grace_period_notice.html'
    
    html_message = render_to_string(template, context)
    plain_message = render_to_string(template.replace('.html', '.txt'), context)
    
    try:
        send_mail(
            subject=subject,
            message=plain_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[subscription.student.email],
            html_message=html_message,
            fail_silently=False
        )
        return True
    except Exception as e:
        print(f"Failed to send grace period notice: {e}")
        return False

def send_suspension_notice(subscription):
    """Send notice that subscription has been suspended"""
    
    context = {
        'student': subscription.student,
        'subscription': subscription,
        'course': subscription.course,
        'amount': subscription.monthly_price,
        'payment_url': f"{settings.SITE_URL}/subscriptions/payment/{subscription.id}/",
        'contact_email': settings.DEFAULT_FROM_EMAIL,
    }
    
    subject = f"Subscription Suspended - {subscription.course.title}"
    template = 'subscriptions/emails/suspension_notice.html'
    
    html_message = render_to_string(template, context)
    plain_message = render_to_string(template.replace('.html', '.txt'), context)
    
    try:
        send_mail(
            subject=subject,
            message=plain_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[subscription.student.email],
            html_message=html_message,
            fail_silently=False
        )
        return True
    except Exception as e:
        print(f"Failed to send suspension notice: {e}")
        return False

def send_level_advancement_notice(subscription, old_level, new_level):
    """Send notice when student advances to new level"""
    
    context = {
        'student': subscription.student,
        'subscription': subscription,
        'course': subscription.course,
        'old_level': old_level,
        'new_level': new_level,
        'old_price': subscription.monthly_price,  # This will be updated after this function
        'new_price': subscription.monthly_price,  # This should be the new price
        'dashboard_url': f"{settings.SITE_URL}/subscriptions/dashboard/",
    }
    
    subject = f"Level Advanced - {subscription.course.title}"
    template = 'subscriptions/emails/level_advancement.html'
    
    html_message = render_to_string(template, context)
    plain_message = render_to_string(template.replace('.html', '.txt'), context)
    
    try:
        send_mail(
            subject=subject,
            message=plain_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[subscription.student.email],
            html_message=html_message,
            fail_silently=False
        )
        return True
    except Exception as e:
        print(f"Failed to send level advancement notice: {e}")
        return False
    

# Integration with placement test completion
# Add this to your updated quiz_results view in quizzes/views.py

# In the placement test completion section, add:
"""
# After proficiency level is updated, create subscription
try:
    from subscriptions.utils import create_subscription_after_placement_test
    
    # Create monthly subscription
    subscription = create_subscription_after_placement_test(
        student=request.user,
        course=quiz.course,
        proficiency_level=new_level
    )
    
    logger.debug(f"✅ Created monthly subscription for {request.user.username}")
    messages.info(request, 
        f"Monthly subscription created! You'll need to pay RWF{subscription.monthly_price} "
        f"monthly to continue accessing {new_level} level content."
    )
    
except Exception as e:
    logger.error(f"❌ Failed to create monthly subscription: {e}")
"""
import logging
from django.template.loader import render_to_string
from django.core.mail import send_mail
from django.conf import settings
from django.utils import timezone
from .models import PaymentReminder

logger = logging.getLogger(__name__)


def send_payment_reminder(subscription, reminder_type):
    """Send payment reminder email to student"""
    
    # Don't send reminders to organization students
    if subscription.is_organization_student:
        logger.info(f"Skipping reminder for organization student: {subscription.student.email}")
        return False
    
    # Check if student has valid email
    if not subscription.student.email:
        logger.error(f"No email address for student: {subscription.student.username}")
        return False
    
    # Calculate days for context
    today = timezone.now().date()
    if subscription.next_billing_date:
        days_until_due = (subscription.next_billing_date - today).days
        days_overdue = max(0, (today - subscription.next_billing_date).days)
    else:
        days_until_due = 0
        days_overdue = 0
    
    # Determine reminder type and subject
    if reminder_type == 'upcoming':
        subject = f"Payment Due Soon - {subscription.course.title}"
        urgency = "upcoming"
    elif reminder_type == 'due_today':
        subject = f"Payment Due Today - {subscription.course.title}"
        urgency = "due_today"
    elif reminder_type == 'overdue' or days_overdue > 0:
        subject = f"Overdue Payment - {subscription.course.title}"
        urgency = "overdue"
    else:
        subject = f"Payment Reminder - {subscription.course.title}"
        urgency = "general"
    
    try:
        logger.info(f"Sending {reminder_type} reminder to: {subscription.student.email}")
        
        # Create HTML email content
        html_message = create_html_email(subscription, urgency, days_until_due, days_overdue)
        
        # Create plain text email content  
        plain_message = create_plain_text_email(subscription, urgency, days_until_due, days_overdue)
        
        # Send email
        send_mail(
            subject=subject,
            message=plain_message,
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@learningspot.com'),
            recipient_list=[subscription.student.email],
            html_message=html_message,
            fail_silently=False
        )
        
        # Create reminder record
        try:
            # Map reminder types to database choices
            db_reminder_type = map_reminder_type(reminder_type)
            
            PaymentReminder.objects.create(
                subscription=subscription,
                reminder_type=db_reminder_type,
                subject=subject,
                email_sent=True,
                email_sent_at=timezone.now()
            )
        except Exception as db_error:
            logger.error(f"Failed to create reminder record: {db_error}")
        
        logger.info(f"Successfully sent payment reminder to: {subscription.student.email}")
        return True
        
    except Exception as e:
        error_msg = f"Failed to send payment reminder to {subscription.student.email}: {str(e)}"
        logger.error(error_msg)
        print(error_msg)  # Also print for immediate visibility
        
        # Create failed reminder record
        try:
            db_reminder_type = map_reminder_type(reminder_type)
            PaymentReminder.objects.create(
                subscription=subscription,
                reminder_type=db_reminder_type,
                subject=f"FAILED: {subject}",
                email_sent=False
            )
        except Exception as db_error:
            logger.error(f"Failed to create failed reminder record: {db_error}")
        
        return False


def map_reminder_type(reminder_type):
    """Map reminder types to database choices"""
    mapping = {
        'upcoming': 'before_due',
        'due_today': 'manual',
        'overdue': 'overdue', 
        'before_due': 'before_due',
        'final_notice': 'final_notice',
        'manual': 'manual'
    }
    return mapping.get(reminder_type, 'manual')


def create_html_email(subscription, urgency, days_until_due, days_overdue):
    """Create HTML email content"""
    
    # Determine status message and styling
    if urgency == 'overdue':
        status_message = f"Your payment is {days_overdue} days overdue."
        urgency_class = "urgent"
        urgency_color = "#dc3545"
    elif urgency == 'due_today':
        status_message = "Your payment is due today."
        urgency_class = "due-today"  
        urgency_color = "#ffc107"
    else:
        status_message = f"Your payment is due in {days_until_due} days."
        urgency_class = "upcoming"
        urgency_color = "#17a2b8"
    
    payment_url = f"{getattr(settings, 'SITE_URL', '')}/subscriptions/payment/{subscription.id}/"
    dashboard_url = f"{getattr(settings, 'SITE_URL', '')}/subscriptions/dashboard/"
    
    html_content = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <style>
            body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; margin: 0; padding: 0; }}
            .container {{ max-width: 600px; margin: 0 auto; background-color: #fff; }}
            .header {{ background-color: #007bff; color: white; padding: 20px; text-align: center; }}
            .content {{ padding: 20px; }}
            .status-alert {{ padding: 15px; margin: 15px 0; border-radius: 5px; font-weight: bold; }}
            .urgent {{ background-color: #dc3545; color: white; }}
            .due-today {{ background-color: #ffc107; color: #212529; }}
            .upcoming {{ background-color: #17a2b8; color: white; }}
            .details {{ background-color: #f8f9fa; padding: 15px; margin: 15px 0; border-left: 4px solid #007bff; border-radius: 5px; }}
            .button {{ display: inline-block; background-color: #28a745; color: white; padding: 12px 24px; text-decoration: none; border-radius: 5px; margin: 10px 5px; font-weight: bold; }}
            .button:hover {{ background-color: #218838; }}
            .footer {{ background-color: #f8f9fa; padding: 15px; text-align: center; color: #6c757d; font-size: 0.9em; }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>Payment Reminder</h1>
                <p>Learning Spot - Your Education Partner</p>
            </div>
            
            <div class="content">
                <p>Dear {subscription.student.get_full_name() or subscription.student.username},</p>
                
                <div class="status-alert {urgency_class}">
                    {status_message}
                </div>
                
                <div class="details">
                    <h3>Payment Details:</h3>
                    <p><strong>Course:</strong> {subscription.course.title}</p>
                    <p><strong>Amount:</strong> RWF {subscription.monthly_price:,.0f}</p>
                    <p><strong>Due Date:</strong> {subscription.next_billing_date.strftime('%B %d, %Y')}</p>
                    <p><strong>Level:</strong> {subscription.proficiency_level.title()}</p>
                </div>
                
                <p>To make your payment, please use <strong>MTN Mobile Money</strong> and upload the proof of payment.</p>
                
                <div style="text-align: center; margin: 20px 0;">
                    <a href="{payment_url}" class="button">Make Payment Now</a>
                    <a href="{dashboard_url}" class="button" style="background-color: #007bff;">View Dashboard</a>
                </div>
                
                <div style="background-color: #e9ecef; padding: 15px; border-radius: 5px; margin: 15px 0;">
                    <h4 style="margin-top: 0;">Payment Instructions:</h4>
                    <ol>
                        <li>Dial <strong>*182*8*1#</strong> on your MTN line</li>
                        <li>Follow the prompts to send money</li>
                        <li>Take a screenshot of the confirmation</li>
                        <li>Upload the proof using the payment button above</li>
                    </ol>
                </div>
                
                <p>If you have any questions or need assistance, please contact our support team.</p>
                
                <p>Best regards,<br><strong>The Learning Spot Team</strong></p>
            </div>
            
            <div class="footer">
                <p>© {timezone.now().year} Learning Spot. All rights reserved.</p>
                <p>This is an automated reminder. Please do not reply to this email.</p>
            </div>
        </div>
    </body>
    </html>
    """
    
    return html_content


def create_plain_text_email(subscription, urgency, days_until_due, days_overdue):
    """Create plain text email content"""
    
    if urgency == 'overdue':
        status_message = f"Your payment is {days_overdue} days overdue."
    elif urgency == 'due_today':
        status_message = "Your payment is due today."
    else:
        status_message = f"Your payment is due in {days_until_due} days."
    
    payment_url = f"{getattr(settings, 'SITE_URL', '')}/subscriptions/payment/{subscription.id}/"
    dashboard_url = f"{getattr(settings, 'SITE_URL', '')}/subscriptions/dashboard/"
    
    return f"""
PAYMENT REMINDER - Learning Spot

Dear {subscription.student.get_full_name() or subscription.student.username},

{status_message}

PAYMENT DETAILS:
- Course: {subscription.course.title}
- Amount: RWF {subscription.monthly_price:,.0f}
- Due Date: {subscription.next_billing_date.strftime('%B %d, %Y')}
- Level: {subscription.proficiency_level.title()}

PAYMENT INSTRUCTIONS:
1. Dial *182*8*1# on your MTN line
2. Follow the prompts to send money
3. Take a screenshot of the confirmation
4. Upload proof at: {payment_url}

You can also visit your dashboard: {dashboard_url}

If you have any questions, please contact our support team.

Best regards,
The Learning Spot Team

---
This is an automated reminder. Please do not reply to this email.
© {timezone.now().year} Learning Spot. All rights reserved.
    """


def test_email_configuration():
    """Test basic email configuration"""
    try:
        logger.info("Testing email configuration...")
        
        # Check required settings
        required_settings = ['EMAIL_HOST', 'EMAIL_HOST_USER', 'DEFAULT_FROM_EMAIL']
        for setting in required_settings:
            if not hasattr(settings, setting) or not getattr(settings, setting):
                logger.error(f"Missing email setting: {setting}")
                return False
        
        # Send test email
        send_mail(
            subject='Test Email from Learning Spot',
            message='This is a test email. If you receive this, your email configuration is working!',
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[settings.EMAIL_HOST_USER],
            fail_silently=False,
        )
        
        logger.info("Test email sent successfully!")
        return True
        
    except Exception as e:
        logger.error(f"Email configuration test failed: {e}")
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
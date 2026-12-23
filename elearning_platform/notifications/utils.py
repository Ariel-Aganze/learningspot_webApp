import html
import re

from django.core.mail import send_mail, EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.conf import settings
from django.utils import timezone

from .models import EmailNotification

def send_email_notification(notification_type, recipient_type, recipient_email, subject, message, html_message=None):
    """
    Utility function to send an email notification and log it in the database.
    
    Args:
        notification_type (str): Type of notification from EmailNotification.NOTIFICATION_TYPES
        recipient_type (str): Type of recipient from EmailNotification.RECIPIENT_TYPES
        recipient_email (str): Email address of the recipient
        subject (str): Email subject
        message (str): Plain text message
        html_message (str, optional): HTML version of the message
    
    Returns:
        EmailNotification: The created notification record
    """
    # Create notification record
    notification = EmailNotification.objects.create(
        notification_type=notification_type,
        recipient_type=recipient_type,
        recipient_email=recipient_email,
        subject=subject,
        message=message
    )
    
    try:
        # Send email
        if html_message:
            email = EmailMultiAlternatives(
                subject=subject,
                body=message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[recipient_email]
            )
            email.attach_alternative(html_message, "text/html")
            email.send()
        else:
            send_mail(
                subject=subject,
                message=message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[recipient_email],
                fail_silently=False,
            )
        
        # Update notification status
        notification.is_sent = True
        notification.save()
        
    except Exception as e:
        # Log error
        notification.error_message = str(e)
        notification.save()
    
    return notification

def render_email_template(template_name, context):
    """
    Renders an email template with the given context.
    
    Args:
        template_name (str): Name of the template file (without extension)
        context (dict): Template context variables
    
    Returns:
        tuple: (subject, html_message, plain_message)
    """
    # Add common template variables
    context['site_name'] = settings.SITE_NAME
    context['current_year'] = timezone.now().year
    
    # Render HTML template
    html_template = f"emails/{template_name}.html"
    html_message = render_to_string(html_template, context)
    
    # Create text version by stripping HTML
    plain_message = strip_tags(html_message)
    
    # Subject: the template's <title>, else the first non-empty text line.
    title = re.search(r"<title[^>]*>(.*?)</title>", html_message, re.S | re.I)
    subject_line = ' '.join(html.unescape(strip_tags(title.group(1))).split()) if title else ''
    if not subject_line:
        subject_line = next((line.strip() for line in plain_message.splitlines() if line.strip()), '')
    subject = subject_line[:200] if subject_line else 'Notification from LearningSpot'
    
    return subject, html_message, plain_message

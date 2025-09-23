# Create this file: subscriptions/test_email_simple.py

from django.core.mail import send_mail
from django.conf import settings
from subscriptions.models import MonthlySubscription

def test_basic_email():
    """Test basic email sending"""
    try:
        print("Testing basic email configuration...")
        print(f"EMAIL_HOST: {getattr(settings, 'EMAIL_HOST', 'Not set')}")
        print(f"EMAIL_HOST_USER: {getattr(settings, 'EMAIL_HOST_USER', 'Not set')}")
        print(f"DEFAULT_FROM_EMAIL: {getattr(settings, 'DEFAULT_FROM_EMAIL', 'Not set')}")
        
        send_mail(
            subject='Test Email from Learning Spot',
            message='This is a test email. If you receive this, your email configuration is working!',
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[settings.EMAIL_HOST_USER],  # Send to yourself
            fail_silently=False,
        )
        print("✅ Test email sent successfully!")
        return True
    except Exception as e:
        print(f"❌ Email test failed: {e}")
        return False

def test_payment_reminder():
    """Test payment reminder with actual subscription"""
    try:
        # Find a subscription to test with
        subscription = MonthlySubscription.objects.filter(
            is_organization_student=False
        ).first()
        
        if not subscription:
            print("❌ No paying subscriptions found for testing")
            return False
        
        print(f"Testing reminder for: {subscription.student.email}")
        
        from subscriptions.notifications import send_payment_reminder
        result = send_payment_reminder(subscription, 'due_today')
        
        if result:
            print("✅ Payment reminder sent successfully!")
        else:
            print("❌ Payment reminder failed!")
            
        return result
        
    except Exception as e:
        print(f"❌ Payment reminder test failed: {e}")
        return False

if __name__ == "__main__":
    print("=== Email Configuration Test ===")
    test_basic_email()
    print("\n=== Payment Reminder Test ===")
    test_payment_reminder()
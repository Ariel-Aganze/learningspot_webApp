from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver
from django.utils import timezone
from .models import MonthlySubscription, MonthlyPayment

@receiver(pre_save, sender=MonthlySubscription)
def update_subscription_status(sender, instance, **kwargs):
    """Update subscription status based on payment status and grace period"""
    
    if instance.pk:  # Only for existing subscriptions
        try:
            old_instance = MonthlySubscription.objects.get(pk=instance.pk)
            
            # If status changed to suspended, log it
            if old_instance.status != 'suspended' and instance.status == 'suspended':
                instance.suspension_date = timezone.now().date()
            
            # If status changed from suspended to active, clear suspension date
            elif old_instance.status == 'suspended' and instance.status == 'active':
                instance.suspension_date = None
                instance.grace_period_start_date = None
                
        except MonthlySubscription.DoesNotExist:
            pass

@receiver(post_save, sender=MonthlyPayment)
def handle_payment_verification(sender, instance, created, **kwargs):
    """Handle subscription updates when payment is verified"""
    
    if not created and instance.status == 'verified':
        subscription = instance.subscription
        
        # Update subscription status to active
        if subscription.status in ['pending_payment', 'grace_period', 'suspended']:
            subscription.reactivate_subscription()
            
            # Update next billing date if this is the first payment
            if not subscription.first_payment_date:
                subscription.first_payment_date = timezone.now().date()
                subscription.save()
            
            subscription.update_next_billing_date()
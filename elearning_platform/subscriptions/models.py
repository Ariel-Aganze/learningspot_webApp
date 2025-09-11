from django.db import models
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
from django.core.validators import MinValueValidator
from decimal import Decimal

User = get_user_model()

class SubscriptionSettings(models.Model):
    """Global settings for subscription management"""
    
    # Grace period settings
    default_grace_period_days = models.PositiveIntegerField(
        default=7,
        help_text="Default grace period in days after payment due date"
    )
    
    # Reminder settings
    reminder_days_before = models.PositiveIntegerField(
        default=3,
        help_text="Days before due date to send payment reminder"
    )
    first_overdue_reminder_days = models.PositiveIntegerField(
        default=1,
        help_text="Days after due date to send first overdue reminder"
    )
    final_notice_days = models.PositiveIntegerField(
        default=5,
        help_text="Days after due date to send final notice"
    )
    
    # Billing settings
    auto_suspend_after_grace = models.BooleanField(
        default=True,
        help_text="Automatically suspend access after grace period"
    )
    allow_partial_payments = models.BooleanField(
        default=False,
        help_text="Allow students to make partial payments"
    )
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "Subscription Settings"
        verbose_name_plural = "Subscription Settings"
    
    def __str__(self):
        return f"Subscription Settings (Grace: {self.default_grace_period_days} days)"
    
    @classmethod
    def get_settings(cls):
        """Get or create subscription settings"""
        settings, created = cls.objects.get_or_create(pk=1)
        return settings


class MonthlySubscription(models.Model):
    """Track monthly subscriptions for students"""
    
    SUBSCRIPTION_STATUS = [
        ('active', 'Active'),
        ('suspended', 'Suspended'),
        ('cancelled', 'Cancelled'),
        ('pending_payment', 'Pending Payment'),
        ('grace_period', 'Grace Period'),
    ]
    
    # Core fields
    student = models.ForeignKey(
        User, 
        on_delete=models.CASCADE, 
        related_name='monthly_subscriptions'
    )
    course = models.ForeignKey(
        'courses.Course', 
        on_delete=models.CASCADE, 
        related_name='monthly_subscriptions'
    )
    proficiency_level = models.CharField(
        max_length=15,
        choices=[
            ('beginner', 'Beginner'),
            ('intermediate', 'Intermediate'),
            ('advanced', 'Advanced'),
        ]
    )
    
    # Pricing
    monthly_price = models.DecimalField(
        max_digits=10, 
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))]
    )
    
    # Billing cycle (30 days from first payment)
    subscription_start_date = models.DateField(
        help_text="Date when subscription started (after placement test)"
    )
    first_payment_date = models.DateField(
        null=True, 
        blank=True,
        help_text="Date of first payment after placement test"
    )
    next_billing_date = models.DateField(
        help_text="Next payment due date"
    )
    
    # Status management
    status = models.CharField(
        max_length=20, 
        choices=SUBSCRIPTION_STATUS, 
        default='pending_payment'
    )
    
    # Grace period (admin configurable per subscription)
    grace_period_days = models.PositiveIntegerField(
        default=7,
        help_text="Grace period in days for this specific subscription"
    )
    grace_period_start_date = models.DateField(
        null=True, 
        blank=True,
        help_text="When grace period started"
    )
    suspension_date = models.DateField(
        null=True, 
        blank=True,
        help_text="Date when subscription was suspended"
    )
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    notes = models.TextField(
        blank=True, 
        null=True,
        help_text="Admin notes about this subscription"
    )
    
    # Level change tracking
    level_changed_at = models.DateTimeField(
        null=True, 
        blank=True,
        help_text="Last time proficiency level was changed"
    )
    previous_level = models.CharField(
        max_length=15,
        blank=True,
        null=True,
        help_text="Previous proficiency level before change"
    )
    
    class Meta:
        unique_together = ['student', 'course']
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.student.username} - {self.course.title} ({self.get_status_display()})"
    
    def is_payment_overdue(self):
        """Check if payment is overdue"""
        return timezone.now().date() > self.next_billing_date and self.status in ['pending_payment', 'grace_period']
    
    def days_overdue(self):
        """Get number of days payment is overdue"""
        if self.is_payment_overdue():
            return (timezone.now().date() - self.next_billing_date).days
        return 0
    
    def is_in_grace_period(self):
        """Check if subscription is in grace period"""
        return (
            self.status == 'grace_period' and 
            self.grace_period_start_date and
            self.days_since_grace_started() <= self.grace_period_days
        )
    
    def days_since_grace_started(self):
        """Get days since grace period started"""
        if self.grace_period_start_date:
            return (timezone.now().date() - self.grace_period_start_date).days
        return 0
    
    def days_left_in_grace(self):
        """Get days left in grace period"""
        if self.is_in_grace_period():
            return self.grace_period_days - self.days_since_grace_started()
        return 0
    
    def should_be_suspended(self):
        """Check if subscription should be suspended"""
        return (
            self.is_payment_overdue() and 
            (not self.is_in_grace_period() or self.days_since_grace_started() > self.grace_period_days)
        )
    
    def start_grace_period(self):
        """Start grace period for this subscription"""
        if not self.grace_period_start_date:
            self.grace_period_start_date = timezone.now().date()
            self.status = 'grace_period'
            self.save()
    
    def suspend_subscription(self):
        """Suspend this subscription"""
        self.status = 'suspended'
        self.suspension_date = timezone.now().date()
        self.save()
    
    def reactivate_subscription(self):
        """Reactivate suspended subscription"""
        self.status = 'active'
        self.suspension_date = None
        self.grace_period_start_date = None
        self.save()
    
    def update_next_billing_date(self):
        """Update next billing date (30 days from last payment)"""
        if self.first_payment_date:
            # Calculate next billing date as 30 days from first payment
            days_since_first = (timezone.now().date() - self.first_payment_date).days
            months_passed = days_since_first // 30
            self.next_billing_date = self.first_payment_date + timedelta(days=(months_passed + 1) * 30)
        else:
            # If no first payment yet, set to 30 days from subscription start
            self.next_billing_date = self.subscription_start_date + timedelta(days=30)
        self.save()
    
    def update_level_and_price(self, new_level):
        """Update proficiency level and price"""
        if new_level != self.proficiency_level:
            # Get new price from course level
            try:
                from courses.models import CourseLevel
                course_level = CourseLevel.objects.get(course=self.course, level=new_level)
                
                self.previous_level = self.proficiency_level
                self.proficiency_level = new_level
                self.monthly_price = course_level.price
                self.level_changed_at = timezone.now()
                self.save()
                
                return True
            except CourseLevel.DoesNotExist:
                return False
        return False
    
    def get_current_month_payment(self):
        """Get current month's payment if exists"""
        current_month = timezone.now().date().replace(day=1)
        return self.payments.filter(payment_month=current_month).first()
    
    def has_access(self):
        """Check if student has access to course content"""
        return self.status in ['active', 'grace_period']


class MonthlyPayment(models.Model):
    """Track individual monthly payments"""
    
    PAYMENT_STATUS = [
        ('pending', 'Pending Verification'),
        ('verified', 'Verified'),
        ('rejected', 'Rejected'),
        ('refunded', 'Refunded'),
    ]
    
    # Core fields
    subscription = models.ForeignKey(
        MonthlySubscription, 
        on_delete=models.CASCADE, 
        related_name='payments'
    )
    payment_month = models.DateField(
        help_text="The month this payment covers (YYYY-MM-01)"
    )
    amount_due = models.DecimalField(
        max_digits=10, 
        decimal_places=2,
        help_text="Amount that was due for this month"
    )
    amount_paid = models.DecimalField(
        max_digits=10, 
        decimal_places=2,
        help_text="Amount actually paid by student"
    )
    
    # Payment details
    payment_proof = models.ImageField(
        upload_to='monthly_payments/',
        help_text="Screenshot/photo of MTN Mobile Money transaction"
    )
    payment_reference = models.CharField(
        max_length=100,
        help_text="MTN Mobile Money transaction reference"
    )
    payment_method = models.CharField(
        max_length=50, 
        default='MTN Mobile Money'
    )
    
    # Status and dates
    status = models.CharField(
        max_length=15, 
        choices=PAYMENT_STATUS, 
        default='pending'
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    due_date = models.DateField()
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        User, 
        on_delete=models.SET_NULL, 
        null=True, 
        blank=True, 
        related_name='verified_monthly_payments'
    )
    
    # Additional fees
    late_fee = models.DecimalField(
        max_digits=8, 
        decimal_places=2, 
        default=0,
        help_text="Late fee added to this payment"
    )
    
    # Admin notes
    admin_notes = models.TextField(
        blank=True, 
        null=True,
        help_text="Admin notes about this payment"
    )
    rejection_reason = models.TextField(
        blank=True,
        null=True,
        help_text="Reason for payment rejection"
    )
    
    class Meta:
        unique_together = ['subscription', 'payment_month']
        ordering = ['-payment_month']
    
    def __str__(self):
        return f"{self.subscription.student.username} - {self.payment_month.strftime('%B %Y')} - {self.get_status_display()}"
    
    def is_overdue(self):
        """Check if this payment is overdue"""
        return timezone.now().date() > self.due_date and self.status == 'pending'
    
    def days_overdue(self):
        """Get number of days this payment is overdue"""
        if self.is_overdue():
            return (timezone.now().date() - self.due_date).days
        return 0
    
    def verify_payment(self, admin_user, notes=None):
        """Verify this payment"""
        self.status = 'verified'
        self.verified_at = timezone.now()
        self.verified_by = admin_user
        if notes:
            self.admin_notes = notes
        self.save()
        
        # Update subscription status
        self.subscription.reactivate_subscription()
        
        # If this is the first payment, set first_payment_date
        if not self.subscription.first_payment_date:
            self.subscription.first_payment_date = timezone.now().date()
            self.subscription.save()
        
        # Update next billing date
        self.subscription.update_next_billing_date()
    
    def reject_payment(self, admin_user, reason):
        """Reject this payment"""
        self.status = 'rejected'
        self.verified_by = admin_user
        self.rejection_reason = reason
        self.save()
    
    def get_total_amount(self):
        """Get total amount including late fees"""
        return self.amount_due + self.late_fee


class PaymentReminder(models.Model):
    """Track payment reminders sent to students"""
    
    REMINDER_TYPES = [
        ('upcoming', 'Upcoming Payment'),
        ('due_today', 'Payment Due Today'),
        ('overdue_1', 'First Overdue Notice'),
        ('overdue_3', 'Second Overdue Notice'),
        ('overdue_5', 'Final Notice'),
        ('grace_period', 'Grace Period Notice'),
        ('suspension_warning', 'Suspension Warning'),
        ('suspended', 'Subscription Suspended'),
    ]
    
    subscription = models.ForeignKey(
        MonthlySubscription, 
        on_delete=models.CASCADE, 
        related_name='reminders'
    )
    payment = models.ForeignKey(
        MonthlyPayment, 
        on_delete=models.CASCADE, 
        related_name='reminders',
        null=True, 
        blank=True
    )
    reminder_type = models.CharField(max_length=20, choices=REMINDER_TYPES)
    
    # Delivery tracking
    sent_at = models.DateTimeField(auto_now_add=True)
    email_sent = models.BooleanField(default=False)
    email_sent_at = models.DateTimeField(null=True, blank=True)
    
    # Content
    subject = models.CharField(max_length=200)
    message = models.TextField()
    
    class Meta:
        ordering = ['-sent_at']
    
    def __str__(self):
        return f"{self.subscription.student.username} - {self.get_reminder_type_display()}"
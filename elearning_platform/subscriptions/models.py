# subscriptions/models.py
from django.db import models
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
from django.core.validators import MinValueValidator
from decimal import Decimal

User = get_user_model()

class SubscriptionSettings(models.Model):
    """Global default settings for subscription management"""
    
    # Global default pricing (used when course-specific settings don't exist)
    default_beginner_price = models.DecimalField(
        max_digits=10, 
        decimal_places=2, 
        default=5000,
        help_text="Default monthly price for beginner level (RWF)"
    )
    default_intermediate_price = models.DecimalField(
        max_digits=10, 
        decimal_places=2, 
        default=7500,
        help_text="Default monthly price for intermediate level (RWF)"
    )
    default_advanced_price = models.DecimalField(
        max_digits=10, 
        decimal_places=2, 
        default=10000,
        help_text="Default monthly price for advanced level (RWF)"
    )
    
    # Global MTN Mobile Money Settings
    default_mtn_payment_number = models.CharField(
        max_length=20,
        default="*182*8*1#",
        help_text="Default MTN Mobile Money payment number or USSD code"
    )
    default_mtn_merchant_code = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        help_text="Default MTN Mobile Money merchant code (if applicable)"
    )
    default_mtn_payment_instructions = models.TextField(
        default="Dial *182*8*1# and follow the prompts to send money",
        help_text="Default instructions for students on how to make MTN payments"
    )
    
    # Global grace period settings
    default_grace_period_days = models.PositiveIntegerField(
        default=7,
        help_text="Default grace period in days after payment due date"
    )
    
    # Global reminder settings
    default_reminder_days_before = models.PositiveIntegerField(
        default=3,
        help_text="Default days before due date to send payment reminder"
    )
    default_first_overdue_reminder_days = models.PositiveIntegerField(
        default=1,
        help_text="Default days after due date to send first overdue reminder"
    )
    default_final_notice_days = models.PositiveIntegerField(
        default=5,
        help_text="Default days after due date to send final notice"
    )
    
    # Global billing settings
    default_auto_suspend_after_grace = models.BooleanField(
        default=True,
        help_text="Default: automatically suspend access after grace period"
    )
    default_allow_partial_payments = models.BooleanField(
        default=False,
        help_text="Default: allow students to make partial payments"
    )
    
    # System settings
    enable_course_specific_settings = models.BooleanField(
        default=True,
        help_text="Allow each course to have its own subscription settings"
    )
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "Global Subscription Settings"
        verbose_name_plural = "Global Subscription Settings"
    
    def __str__(self):
        return f"Global Settings (Default Beginner: {self.default_beginner_price})"
    
    @classmethod
    def get_settings(cls):
        """Get or create global subscription settings"""
        settings, created = cls.objects.get_or_create(pk=1)
        return settings
    
    def get_default_price_for_level(self, level):
        """Get default price for specific level"""
        prices = {
            'beginner': self.default_beginner_price,
            'intermediate': self.default_intermediate_price,
            'advanced': self.default_advanced_price
        }
        return prices.get(level, self.default_beginner_price)


class MonthlySubscription(models.Model):
    """Track monthly subscriptions for students"""
    
    SUBSCRIPTION_STATUS = [
        ('active', 'Active'),
        ('suspended', 'Suspended'),
        ('cancelled', 'Cancelled'),
        ('pending_payment', 'Pending Payment'),
        ('grace_period', 'Grace Period'),
    ]
    
    LEVEL_CHOICES = [
        ('beginner', 'Beginner'),
        ('intermediate', 'Intermediate'),
        ('advanced', 'Advanced')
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
        related_name='subscriptions'
    )
    proficiency_level = models.CharField(
        max_length=20,
        choices=LEVEL_CHOICES
    )
    
    # Organization exemption
    is_organization_student = models.BooleanField(
        default=False,
        help_text="If True, student doesn't need to pay (organization covers costs)"
    )
    organization = models.ForeignKey(
        'accounts.Organization',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='subscriptions'
    )
    
    # Pricing and billing
    monthly_price = models.DecimalField(
        max_digits=8, 
        decimal_places=2
    )
    subscription_start_date = models.DateField()
    next_billing_date = models.DateField()
    first_payment_date = models.DateField(null=True, blank=True)
    
    # Status tracking
    status = models.CharField(
        max_length=20, 
        choices=SUBSCRIPTION_STATUS, 
        default='pending_payment'
    )
    grace_period_days = models.PositiveIntegerField(default=7)
    grace_period_start_date = models.DateField(null=True, blank=True)
    suspension_date = models.DateField(null=True, blank=True)
    
    # Level tracking
    previous_level = models.CharField(max_length=20, blank=True, null=True)
    level_changed_at = models.DateTimeField(null=True, blank=True)
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        unique_together = ['student', 'course']
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.student.username} - {self.course.title} ({self.proficiency_level})"
    
    def save(self, *args, **kwargs):
        # Set organization status if student belongs to organization
        profile = getattr(self.student, 'student_profile', None)
        if profile and profile.organization:
            org = profile.organization
            if profile.has_active_training:
                self.is_organization_student = True
                self.organization = org
                self.status = 'active'  # Organization students are automatically active
        
        super().save(*args, **kwargs)
    
    def has_access(self):
        """Check if student has access to course content"""
        # Organization students always have access
        if self.is_organization_student and self.organization:
            profile = getattr(self.student, 'student_profile', None)
            if profile and profile.organization_id == self.organization_id and profile.has_active_training:
                return True
        
        # Courses without a monthly fee are open once registered
        if not self.course.charge_monthly_fee and self.status != 'cancelled':
            return True
        
        # Regular students need active or grace period status
        return self.status in ['active', 'grace_period']
    
    def requires_payment(self):
        """Check if student needs to make payments"""
        return not self.is_organization_student and self.course.charge_monthly_fee
    
    def is_overdue(self):
        """Check if subscription has overdue payments"""
        if not self.requires_payment():
            return False
        
        return (timezone.now().date() > self.next_billing_date and 
                self.status in ['pending_payment', 'grace_period'])
    
    def days_overdue(self):
        """Get number of days overdue"""
        if self.is_overdue():
            return (timezone.now().date() - self.next_billing_date).days
        return 0
    
    def start_grace_period(self):
        """Start grace period for this subscription"""
        if self.requires_payment() and self.status == 'pending_payment':
            self.status = 'grace_period'
            self.grace_period_start_date = timezone.now().date()
            self.save()
    
    def suspend_subscription(self):
        """Suspend this subscription"""
        if self.requires_payment():
            self.status = 'suspended'
            self.suspension_date = timezone.now().date()
            self.save()
    
    def reactivate_subscription(self):
        """Reactivate suspended subscription"""
        if self.status in ['suspended', 'grace_period', 'pending_payment']:
            self.status = 'active'
            self.suspension_date = None
            self.grace_period_start_date = None
            self.save()
    
    def update_next_billing_date(self):
        """Update next billing date (30 days from last payment)"""
        if not self.requires_payment():
            return
        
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
            # Programs without levels keep the same price for every level.
            new_price = get_effective_subscription_settings(self.course).get_price_for_level(new_level)
            
            self.previous_level = self.proficiency_level
            self.proficiency_level = new_level
            self.monthly_price = new_price
            self.level_changed_at = timezone.now()
            self.save()
            
            return True
        return False
    
    def get_current_month_payment(self):
        """Get current month's payment if exists"""
        current_month = timezone.now().date().replace(day=1)
        return self.payments.filter(payment_month=current_month).first()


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
        default=0,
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
        
        # Set first payment date if this is the first payment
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


class PaymentReminder(models.Model):
    """Track payment reminders sent to students"""
    
    REMINDER_TYPES = [
        ('before_due', 'Before Due Date'),
        ('overdue', 'Overdue Payment'),
        ('final_notice', 'Final Notice'),
        ('manual', 'Manual Reminder'),
    ]
    
    subscription = models.ForeignKey(
        MonthlySubscription,
        on_delete=models.CASCADE,
        related_name='reminders'
    )
    reminder_type = models.CharField(
        max_length=20,
        choices=REMINDER_TYPES
    )
    sent_at = models.DateTimeField(auto_now_add=True)
    sent_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    
    # Email details
    subject = models.CharField(max_length=200, blank=True)
    email_sent = models.BooleanField(default=False)
    email_sent_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        ordering = ['-sent_at']
    
    def __str__(self):
        return f"{self.subscription.student.username} - {self.get_reminder_type_display()}"
    
class CourseSubscriptionSettings(models.Model):
    """Course-specific subscription settings and pricing"""
    
    course = models.OneToOneField(
        'courses.Course',
        on_delete=models.CASCADE,
        related_name='subscription_settings'
    )
    
    # Course-specific pricing
    beginner_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=5000,
        help_text="Monthly price for beginner level (RWF)"
    )
    intermediate_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=7500,
        help_text="Monthly price for intermediate level (RWF)"
    )
    advanced_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=10000,
        help_text="Monthly price for advanced level (RWF)"
    )
    
    # Course-specific MTN Mobile Money Settings
    mtn_payment_number = models.CharField(
        max_length=20,
        default="*182*8*1#",
        help_text="MTN Mobile Money payment number or USSD code for this course"
    )
    mtn_merchant_code = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        help_text="MTN Mobile Money merchant code (if applicable)"
    )
    mtn_payment_instructions = models.TextField(
        default="Dial *182*8*1# and follow the prompts to send money",
        help_text="Course-specific instructions for students on how to make MTN payments"
    )
    
    # Course-specific grace period settings
    default_grace_period_days = models.PositiveIntegerField(
        default=7,
        help_text="Grace period in days after payment due date for this course"
    )
    
    # Course-specific reminder settings
    reminder_days_before = models.PositiveIntegerField(
        default=3,
        help_text="Days before due date to send payment reminder for this course"
    )
    first_overdue_reminder_days = models.PositiveIntegerField(
        default=1,
        help_text="Days after due date to send first overdue reminder"
    )
    final_notice_days = models.PositiveIntegerField(
        default=5,
        help_text="Days after due date to send final notice"
    )
    
    # Course-specific billing settings
    auto_suspend_after_grace = models.BooleanField(
        default=True,
        help_text="Automatically suspend access after grace period for this course"
    )
    allow_partial_payments = models.BooleanField(
        default=False,
        help_text="Allow students to make partial payments for this course"
    )
    
    # Course subscription settings
    is_subscription_enabled = models.BooleanField(
        default=True,
        help_text="Enable monthly subscriptions for this course"
    )
    max_subscribers = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Maximum number of subscribers for this course (optional)"
    )
    subscription_start_date = models.DateField(
        null=True,
        blank=True,
        help_text="Date when subscriptions become available for this course"
    )
    subscription_end_date = models.DateField(
        null=True,
        blank=True,
        help_text="Date when subscriptions close for this course (optional)"
    )
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "Course Subscription Settings"
        verbose_name_plural = "Course Subscription Settings"
    
    def __str__(self):
        return f"{self.course.title} - Subscription Settings"
    
    @classmethod
    def get_or_create_for_course(cls, course):
        """Get or create settings for a specific course"""
        settings, created = cls.objects.get_or_create(
            course=course,
            defaults={
                'beginner_price': 5000,
                'intermediate_price': 7500,
                'advanced_price': 10000,
            }
        )
        return settings
    
    def get_price_for_level(self, level):
        """Get price for specific level for this course"""
        if not self.course.charge_monthly_fee:
            return 0
        if not self.course.has_levels:
            return self.course.flat_monthly_price or 0
        prices = {
            'beginner': self.beginner_price,
            'intermediate': self.intermediate_price,
            'advanced': self.advanced_price
        }
        return prices.get(level, self.beginner_price)
    
    def is_subscription_available(self):
        """Check if subscriptions are currently available for this course"""
        if not self.is_subscription_enabled:
            return False
        
        today = timezone.now().date()
        
        # Check start date
        if self.subscription_start_date and today < self.subscription_start_date:
            return False
        
        # Check end date
        if self.subscription_end_date and today > self.subscription_end_date:
            return False
        
        # Check max subscribers
        if self.max_subscribers:
            current_subscribers = self.course.subscriptions.filter(
                status__in=['active', 'pending_payment', 'grace_period']
            ).count()
            if current_subscribers >= self.max_subscribers:
                return False
        
        return True
    
    def get_current_subscribers_count(self):
        """Get current number of active subscribers"""
        return self.course.subscriptions.filter(
            status__in=['active', 'pending_payment', 'grace_period']
        ).count()

# Helper function to get effective settings for a course
def get_effective_subscription_settings(course):
    """Get effective subscription settings for a course (course-specific or global defaults)"""
    global_settings = SubscriptionSettings.get_settings()
    
    if global_settings.enable_course_specific_settings:
        try:
            return course.subscription_settings
        except CourseSubscriptionSettings.DoesNotExist:
            # Create course-specific settings with global defaults
            return CourseSubscriptionSettings.get_or_create_for_course(course)
    else:
        # Return a mock object with global settings
        class GlobalSettingsAdapter:
            def __init__(self, global_settings):
                self.course = course
                self.beginner_price = global_settings.default_beginner_price
                self.intermediate_price = global_settings.default_intermediate_price
                self.advanced_price = global_settings.default_advanced_price
                self.mtn_payment_number = global_settings.default_mtn_payment_number
                self.mtn_merchant_code = global_settings.default_mtn_merchant_code
                self.mtn_payment_instructions = global_settings.default_mtn_payment_instructions
                self.default_grace_period_days = global_settings.default_grace_period_days
                self.reminder_days_before = global_settings.default_reminder_days_before
                self.first_overdue_reminder_days = global_settings.default_first_overdue_reminder_days
                self.final_notice_days = global_settings.default_final_notice_days
                self.auto_suspend_after_grace = global_settings.default_auto_suspend_after_grace
                self.allow_partial_payments = global_settings.default_allow_partial_payments
                self.is_subscription_enabled = True
                self.max_subscribers = None
                self.subscription_start_date = None
                self.subscription_end_date = None
            
            def get_price_for_level(self, level):
                if not self.course.charge_monthly_fee:
                    return 0
                if not self.course.has_levels:
                    return self.course.flat_monthly_price or 0
                prices = {
                    'beginner': self.beginner_price,
                    'intermediate': self.intermediate_price,
                    'advanced': self.advanced_price
                }
                return prices.get(level, self.beginner_price)
            
            def is_subscription_available(self):
                return True
            
            def get_current_subscribers_count(self):
                return self.course.subscriptions.filter(
                    status__in=['active', 'pending_payment', 'grace_period']
                ).count()
        
        return GlobalSettingsAdapter(global_settings)
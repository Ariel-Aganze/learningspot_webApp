from django.contrib import admin
from django.utils import timezone
from django.db.models import Count, Sum
from .models import (
    SubscriptionSettings, 
    MonthlySubscription, 
    MonthlyPayment, 
    PaymentReminder
)

@admin.register(SubscriptionSettings)
class SubscriptionSettingsAdmin(admin.ModelAdmin):
    fieldsets = (
        ('Grace Period Settings', {
            'fields': ('default_grace_period_days',)
        }),
        ('Reminder Settings', {
            'fields': (
                'reminder_days_before',
                'first_overdue_reminder_days', 
                'final_notice_days'
            )
        }),
        ('Billing Settings', {
            'fields': ('auto_suspend_after_grace', 'allow_partial_payments')
        })
    )
    
    def has_add_permission(self, request):
        # Only allow one settings instance
        return not SubscriptionSettings.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(MonthlySubscription)
class MonthlySubscriptionAdmin(admin.ModelAdmin):
    list_display = [
        'student', 'course', 'proficiency_level', 'monthly_price', 
        'status', 'next_billing_date', 'days_overdue_display'
    ]
    list_filter = ['status', 'proficiency_level', 'course', 'created_at']
    search_fields = ['student__username', 'student__email', 'course__title']
    readonly_fields = ['created_at', 'updated_at', 'level_changed_at']
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('student', 'course', 'proficiency_level', 'monthly_price')
        }),
        ('Billing Cycle', {
            'fields': (
                'subscription_start_date', 'first_payment_date', 
                'next_billing_date'
            )
        }),
        ('Status Management', {
            'fields': (
                'status', 'grace_period_days', 'grace_period_start_date',
                'suspension_date'
            )
        }),
        ('Level Changes', {
            'fields': ('previous_level', 'level_changed_at'),
            'classes': ('collapse',)
        }),
        ('Notes', {
            'fields': ('notes',),
            'classes': ('collapse',)
        }),
        ('Metadata', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )
    
    actions = ['suspend_subscriptions', 'reactivate_subscriptions', 'start_grace_period']
    
    def days_overdue_display(self, obj):
        if obj.is_payment_overdue():
            return f"{obj.days_overdue()} days"
        return "Not overdue"
    days_overdue_display.short_description = "Days Overdue"
    
    def suspend_subscriptions(self, request, queryset):
        count = 0
        for subscription in queryset:
            if subscription.status != 'suspended':
                subscription.suspend_subscription()
                count += 1
        self.message_user(request, f"Suspended {count} subscriptions.")
    suspend_subscriptions.short_description = "Suspend selected subscriptions"
    
    def reactivate_subscriptions(self, request, queryset):
        count = 0
        for subscription in queryset:
            if subscription.status == 'suspended':
                subscription.reactivate_subscription()
                count += 1
        self.message_user(request, f"Reactivated {count} subscriptions.")
    reactivate_subscriptions.short_description = "Reactivate selected subscriptions"
    
    def start_grace_period(self, request, queryset):
        count = 0
        for subscription in queryset:
            if subscription.status == 'pending_payment':
                subscription.start_grace_period()
                count += 1
        self.message_user(request, f"Started grace period for {count} subscriptions.")
    start_grace_period.short_description = "Start grace period for selected subscriptions"

@admin.register(MonthlyPayment)
class MonthlyPaymentAdmin(admin.ModelAdmin):
    list_display = [
        'subscription_student', 'subscription_course', 'payment_month', 
        'amount_due', 'amount_paid', 'status', 'submitted_at', 'days_overdue_display'
    ]
    list_filter = ['status', 'payment_month', 'submitted_at']
    search_fields = [
        'subscription__student__username', 
        'subscription__student__email',
        'subscription__course__title',
        'payment_reference'
    ]
    readonly_fields = ['submitted_at', 'verified_at']
    
    fieldsets = (
        ('Payment Information', {
            'fields': ('subscription', 'payment_month', 'amount_due', 'amount_paid')
        }),
        ('Payment Details', {
            'fields': ('payment_proof', 'payment_reference', 'payment_method')
        }),
        ('Status & Verification', {
            'fields': ('status', 'due_date', 'verified_at', 'verified_by')
        }),
        ('Additional Fees', {
            'fields': ('late_fee',)
        }),
        ('Admin Notes', {
            'fields': ('admin_notes', 'rejection_reason'),
            'classes': ('collapse',)
        })
    )
    
    actions = ['verify_payments', 'reject_payments']
    
    def subscription_student(self, obj):
        return obj.subscription.student.username
    subscription_student.short_description = "Student"
    
    def subscription_course(self, obj):
        return obj.subscription.course.title
    subscription_course.short_description = "Course"
    
    def days_overdue_display(self, obj):
        if obj.is_overdue():
            return f"{obj.days_overdue()} days"
        return "Not overdue"
    days_overdue_display.short_description = "Days Overdue"
    
    def verify_payments(self, request, queryset):
        count = 0
        for payment in queryset.filter(status='pending'):
            payment.verify_payment(request.user, "Bulk verified by admin")
            count += 1
        self.message_user(request, f"Verified {count} payments.")
    verify_payments.short_description = "Verify selected payments"
    
    def reject_payments(self, request, queryset):
        count = 0
        for payment in queryset.filter(status='pending'):
            payment.reject_payment(request.user, "Bulk rejected by admin")
            count += 1
        self.message_user(request, f"Rejected {count} payments.")
    reject_payments.short_description = "Reject selected payments"

@admin.register(PaymentReminder)
class PaymentReminderAdmin(admin.ModelAdmin):
    list_display = [
        'subscription_student', 'reminder_type', 'sent_at', 
        'email_sent', 'subject'
    ]
    list_filter = ['reminder_type', 'email_sent', 'sent_at']
    search_fields = [
        'subscription__student__username',
        'subscription__student__email',
        'subject'
    ]
    readonly_fields = ['sent_at', 'email_sent_at']
    
    def subscription_student(self, obj):
        return obj.subscription.student.username
    subscription_student.short_description = "Student"


# Step 4: subscriptions/apps.py
from django.apps import AppConfig

class SubscriptionsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'subscriptions'
    verbose_name = 'Monthly Subscriptions'


# Step 5: Create and run migrations
# Run these commands in your terminal:
# python manage.py makemigrations subscriptions
# python manage.py migrate

# Step 6: subscriptions/utils.py - Utility functions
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
# subscriptions/admin.py
from django.contrib import admin
from django.utils.html import format_html
from django.urls import reverse
from django.utils import timezone
from .models import MonthlySubscription, MonthlyPayment, PaymentReminder, SubscriptionSettings

@admin.register(SubscriptionSettings)
class SubscriptionSettingsAdmin(admin.ModelAdmin):
    list_display = [
        'default_beginner_price', 'default_intermediate_price', 'default_advanced_price',
        'default_grace_period_days', 'default_reminder_days_before'
    ]
    
    fieldsets = (
        ('System Settings', {
            'fields': ('enable_course_specific_settings',),
            'description': 'Global system configuration'
        }),
        ('Default Pricing Settings', {
            'fields': ('default_beginner_price', 'default_intermediate_price', 'default_advanced_price'),
            'description': 'Set default monthly prices for each proficiency level'
        }),
        ('Default Grace Period Settings', {
            'fields': ('default_grace_period_days', 'default_auto_suspend_after_grace'),
            'description': 'Configure default grace period for late payments'
        }),
        ('Default Reminder Settings', {
            'fields': ('default_reminder_days_before', 'default_first_overdue_reminder_days', 'default_final_notice_days'),
            'description': 'Configure when to send payment reminders'
        }),
        ('Default Payment Settings', {
            'fields': ('default_allow_partial_payments', 'default_mtn_payment_number', 'default_mtn_merchant_code', 'default_mtn_payment_instructions'),
            'description': 'Default payment options and MTN settings'
        })
    )
    
    def has_add_permission(self, request):
        # Only allow one settings instance
        return not SubscriptionSettings.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        # Don't allow deletion of settings
        return False

@admin.register(MonthlySubscription)
class MonthlySubscriptionAdmin(admin.ModelAdmin):
    list_display = [
        'student_name', 'course_title', 'proficiency_level', 'monthly_price',
        'status', 'is_organization_student', 'subscription_start_date', 'next_billing_date'
    ]
    list_filter = [
        'status', 'proficiency_level', 'is_organization_student', 
        'subscription_start_date', 'course'
    ]
    search_fields = [
        'student__username', 'student__email', 
        'student__first_name', 'student__last_name',
        'course__title'
    ]
    readonly_fields = ['created_at', 'updated_at', 'level_changed_at']
    
    fieldsets = (
        ('Student Information', {
            'fields': ('student', 'course', 'proficiency_level')
        }),
        ('Organization Status', {
            'fields': ('is_organization_student', 'organization'),
            'description': 'Organization students get free access'
        }),
        ('Pricing & Billing', {
            'fields': ('monthly_price', 'subscription_start_date', 'next_billing_date', 'first_payment_date')
        }),
        ('Status & Grace Period', {
            'fields': ('status', 'grace_period_days', 'grace_period_start_date', 'suspension_date')
        }),
        ('Level Changes', {
            'fields': ('previous_level', 'level_changed_at'),
            'classes': ('collapse',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )
    
    actions = ['grant_free_access', 'revoke_free_access', 'suspend_subscriptions', 'reactivate_subscriptions']
    
    def student_name(self, obj):
        return obj.student.get_full_name() or obj.student.username
    student_name.short_description = "Student"
    
    def course_title(self, obj):
        return obj.course.title
    course_title.short_description = "Course"
    
    def grant_free_access(self, request, queryset):
        count = 0
        for subscription in queryset:
            subscription.is_organization_student = True
            subscription.status = 'active'
            subscription.save()
            count += 1
        self.message_user(request, f"Granted free access to {count} subscriptions.")
    grant_free_access.short_description = "Grant free access (organization status)"
    
    def revoke_free_access(self, request, queryset):
        count = 0
        for subscription in queryset.filter(is_organization_student=True):
            subscription.is_organization_student = False
            subscription.organization = None
            subscription.status = 'pending_payment'
            subscription.save()
            count += 1
        self.message_user(request, f"Revoked free access from {count} subscriptions.")
    revoke_free_access.short_description = "Revoke free access (require payment)"
    
    def suspend_subscriptions(self, request, queryset):
        count = 0
        for subscription in queryset.filter(is_organization_student=False):
            subscription.suspend_subscription()
            count += 1
        self.message_user(request, f"Suspended {count} subscriptions.")
    suspend_subscriptions.short_description = "Suspend selected subscriptions"
    
    def reactivate_subscriptions(self, request, queryset):
        count = 0
        for subscription in queryset:
            subscription.reactivate_subscription()
            count += 1
        self.message_user(request, f"Reactivated {count} subscriptions.")
    reactivate_subscriptions.short_description = "Reactivate selected subscriptions"

@admin.register(MonthlyPayment)
class MonthlyPaymentAdmin(admin.ModelAdmin):
    list_display = [
        'student_name', 'course_name', 'payment_month', 
        'amount_due', 'amount_paid', 'status', 'submitted_at', 'days_overdue_display'
    ]
    list_filter = ['status', 'payment_month', 'submitted_at', 'verified_at']
    search_fields = [
        'subscription__student__username', 
        'subscription__student__email',
        'subscription__course__title',
        'payment_reference'
    ]
    readonly_fields = ['submitted_at', 'verified_at', 'days_overdue_display']
    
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
    
    def student_name(self, obj):
        return obj.subscription.student.get_full_name() or obj.subscription.student.username
    student_name.short_description = "Student"
    
    def course_name(self, obj):
        return obj.subscription.course.title
    course_name.short_description = "Course"
    
    def days_overdue_display(self, obj):
        if obj.is_overdue():
            days = obj.days_overdue()
            return format_html('<span style="color: red; font-weight: bold;">{} days</span>', days)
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
        'student_name', 'course_name', 'reminder_type', 'sent_at', 
        'email_sent', 'subject'
    ]
    list_filter = ['reminder_type', 'email_sent', 'sent_at']
    search_fields = [
        'subscription__student__username',
        'subscription__student__email',
        'subscription__course__title',
        'subject'
    ]
    readonly_fields = ['sent_at', 'email_sent_at']
    
    def student_name(self, obj):
        return obj.subscription.student.get_full_name() or obj.subscription.student.username
    student_name.short_description = "Student"
    
    def course_name(self, obj):
        return obj.subscription.course.title
    course_name.short_description = "Course"
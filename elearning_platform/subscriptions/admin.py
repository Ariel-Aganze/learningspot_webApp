# subscriptions/admin.py
from django.contrib import admin
from django.utils.html import format_html
from django.urls import reverse
from django.utils import timezone
from .models import MonthlySubscription, MonthlyPayment, PaymentReminder, SubscriptionSettings

@admin.register(SubscriptionSettings)
class SubscriptionSettingsAdmin(admin.ModelAdmin):
    list_display = [
        'beginner_price', 'intermediate_price', 'advanced_price',
        'default_grace_period_days', 'reminder_days_before'
    ]
    
    fieldsets = (
        ('Pricing Settings', {
            'fields': ('beginner_price', 'intermediate_price', 'advanced_price'),
            'description': 'Set monthly prices for each proficiency level'
        }),
        ('Grace Period Settings', {
            'fields': ('default_grace_period_days', 'auto_suspend_after_grace'),
            'description': 'Configure grace period for late payments'
        }),
        ('Reminder Settings', {
            'fields': ('reminder_days_before', 'first_overdue_reminder_days', 'final_notice_days'),
            'description': 'Configure when to send payment reminders'
        }),
        ('Payment Settings', {
            'fields': ('allow_partial_payments',),
            'description': 'Additional payment options'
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


# subscriptions/forms.py
from django import forms
from .models import MonthlyPayment, SubscriptionSettings

class MonthlyPaymentForm(forms.ModelForm):
    """Form for students to submit monthly payment proof"""
    
    class Meta:
        model = MonthlyPayment
        fields = ['payment_proof', 'payment_reference']
        widgets = {
            'payment_proof': forms.FileInput(attrs={
                'class': 'form-control',
                'accept': 'image/*',
                'required': True
            }),
            'payment_reference': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter MTN Mobile Money transaction reference',
                'required': True
            })
        }
        labels = {
            'payment_proof': 'Payment Screenshot/Photo',
            'payment_reference': 'Transaction Reference'
        }
        help_texts = {
            'payment_proof': 'Upload a clear screenshot or photo of your MTN Mobile Money transaction receipt',
            'payment_reference': 'Enter the transaction reference number from your payment receipt'
        }
    
    def clean_payment_proof(self):
        payment_proof = self.cleaned_data.get('payment_proof')
        if payment_proof:
            # Check file size (max 5MB)
            if payment_proof.size > 5 * 1024 * 1024:
                raise forms.ValidationError('File size must be less than 5MB')
            
            # Check file type
            if not payment_proof.content_type.startswith('image/'):
                raise forms.ValidationError('Please upload an image file')
        
        return payment_proof
    
    def clean_payment_reference(self):
        payment_reference = self.cleaned_data.get('payment_reference')
        if payment_reference:
            # Remove spaces and validate length
            payment_reference = payment_reference.strip()
            if len(payment_reference) < 5:
                raise forms.ValidationError('Payment reference must be at least 5 characters long')
        
        return payment_reference


class SubscriptionSettingsForm(forms.ModelForm):
    """Form for admin to manage subscription settings"""
    
    class Meta:
        model = SubscriptionSettings
        fields = [
            'beginner_price',
            'intermediate_price', 
            'advanced_price',
            'mtn_payment_number',
            'mtn_merchant_code',
            'mtn_payment_instructions',
            'default_grace_period_days',
            'reminder_days_before',
            'first_overdue_reminder_days',
            'final_notice_days',
            'auto_suspend_after_grace',
            'allow_partial_payments'
        ]
        widgets = {
            'beginner_price': forms.NumberInput(attrs={
                'class': 'form-control form-control-custom',
                'min': 0,
                'step': '100',
                'id': 'id_beginner_price'
            }),
            'intermediate_price': forms.NumberInput(attrs={
                'class': 'form-control form-control-custom',
                'min': 0,
                'step': '100',
                'id': 'id_intermediate_price'
            }),
            'advanced_price': forms.NumberInput(attrs={
                'class': 'form-control form-control-custom',
                'min': 0,
                'step': '100',
                'id': 'id_advanced_price'
            }),
            'mtn_payment_number': forms.TextInput(attrs={
                'class': 'form-control form-control-custom',
                'placeholder': 'e.g., *182*8*1# or +250788123456'
            }),
            'mtn_merchant_code': forms.TextInput(attrs={
                'class': 'form-control form-control-custom',
                'placeholder': 'Optional merchant code'
            }),
            'mtn_payment_instructions': forms.Textarea(attrs={
                'class': 'form-control form-control-custom',
                'rows': 3,
                'placeholder': 'Instructions for students on how to make payments...'
            }),
            'default_grace_period_days': forms.NumberInput(attrs={
                'class': 'form-control form-control-custom',
                'min': 1,
                'max': 30
            }),
            'reminder_days_before': forms.NumberInput(attrs={
                'class': 'form-control form-control-custom',
                'min': 1,
                'max': 14
            }),
            'first_overdue_reminder_days': forms.NumberInput(attrs={
                'class': 'form-control form-control-custom',
                'min': 1,
                'max': 7
            }),
            'final_notice_days': forms.NumberInput(attrs={
                'class': 'form-control form-control-custom',
                'min': 3,
                'max': 14
            }),
            'auto_suspend_after_grace': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'allow_partial_payments': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            })
        }
        labels = {
            'beginner_price': 'Beginner Level Monthly Price (RWF)',
            'intermediate_price': 'Intermediate Level Monthly Price (RWF)',
            'advanced_price': 'Advanced Level Monthly Price (RWF)',
            'mtn_payment_number': 'MTN Mobile Money Number/Code',
            'mtn_merchant_code': 'MTN Merchant Code (Optional)',
            'mtn_payment_instructions': 'Payment Instructions for Students',
            'default_grace_period_days': 'Default Grace Period (Days)',
            'reminder_days_before': 'Days Before Due Date to Send Reminder',
            'first_overdue_reminder_days': 'Days After Due Date for First Overdue Notice',
            'final_notice_days': 'Days After Due Date for Final Notice',
            'auto_suspend_after_grace': 'Automatically Suspend After Grace Period',
            'allow_partial_payments': 'Allow Partial Payments'
        }
        help_texts = {
            'beginner_price': 'Monthly fee for beginner level students',
            'intermediate_price': 'Monthly fee for intermediate level students', 
            'advanced_price': 'Monthly fee for advanced level students',
            'mtn_payment_number': 'The number or USSD code students should use to make payments',
            'mtn_merchant_code': 'Your MTN Mobile Money merchant code if you have one',
            'mtn_payment_instructions': 'Clear instructions to help students make payments successfully',
            'default_grace_period_days': 'Number of days after due date before suspension',
            'reminder_days_before': 'Send payment reminder this many days before due date',
            'first_overdue_reminder_days': 'Send first overdue notice this many days after due date',
            'final_notice_days': 'Send final notice this many days after due date',
            'auto_suspend_after_grace': 'Automatically suspend access when grace period expires',
            'allow_partial_payments': 'Allow students to make partial monthly payments'
        }
    
    def clean(self):
        cleaned_data = super().clean()
        beginner_price = cleaned_data.get('beginner_price')
        intermediate_price = cleaned_data.get('intermediate_price')
        advanced_price = cleaned_data.get('advanced_price')
        
        # # Validate that prices are logical (optional warning)
        # if beginner_price and intermediate_price and advanced_price:
        #     if intermediate_price < beginner_price:
        #         self.add_error('intermediate_price', 'Intermediate price is usually higher than beginner price')
        #     if advanced_price < intermediate_price:
        #         self.add_error('advanced_price', 'Advanced price is usually higher than intermediate price')
        
        return cleaned_data
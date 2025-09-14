from django import forms
from .models import MonthlyPayment, SubscriptionSettings, MonthlySubscription
from .models import CourseSubscriptionSettings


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
            'default_grace_period_days',
            'default_reminder_days_before',
            'default_first_overdue_reminder_days',
            'default_final_notice_days',
            'default_auto_suspend_after_grace',
            'default_allow_partial_payments'
        ]
        widgets = {
            'default_grace_period_days': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 1,
                'max': 30
            }),
            'default_reminder_days_before': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 1,
                'max': 14
            }),
            'default_first_overdue_reminder_days': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 1,
                'max': 7
            }),
            'default_final_notice_days': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 3,
                'max': 14
            }),
            'default_auto_suspend_after_grace': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'default_allow_partial_payments': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            })
        }
        labels = {
            'default_grace_period_days': 'Default Grace Period (Days)',
            'default_reminder_days_before': 'Days Before Due Date to Send Reminder',
            'default_first_overdue_reminder_days': 'Days After Due Date for First Overdue Notice',
            'default_final_notice_days': 'Days After Due Date for Final Notice',
            'default_auto_suspend_after_grace': 'Automatically Suspend After Grace Period',
            'default_allow_partial_payments': 'Allow Partial Payments'
        }



class BulkSubscriptionActionForm(forms.Form):
    """Form for bulk actions on subscriptions"""
    
    ACTION_CHOICES = [
        # Extend Options
        ('extend_30', '➕ Extend 30 Days'),
        ('extend_60', '➕ Extend 60 Days'), 
        ('extend_custom', '➕ Extend Custom Days'),
        
        # Deduct Options
        ('deduct_30', '➖ Deduct 30 Days'),
        ('deduct_60', '➖ Deduct 60 Days'),
        ('deduct_custom', '➖ Deduct Custom Days'),
        
        # Status Management
        ('suspend', '⏸️ Suspend Subscriptions'),
        ('unsuspend', '▶️ Unsuspend/Reactivate'),
        ('reactivate', '🔄 Reactivate All'),
        
        # Communication
        ('send_reminders', '📧 Send Payment Reminders'),
    ]
    
    action = forms.ChoiceField(
        choices=ACTION_CHOICES,
        widget=forms.Select(attrs={'class': 'form-control'})
    )
    
    subscription_ids = forms.CharField(
        widget=forms.HiddenInput()
    )
    
    # Optional fields for specific actions
    custom_days = forms.IntegerField(
        required=False,
        min_value=1,
        max_value=365,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter days (1-365)',
            'min': 1,
            'max': 365
        }),
        help_text='Number of days to extend or deduct'
    )
    
    def clean(self):
        cleaned_data = super().clean()
        action = cleaned_data.get('action')
        custom_days = cleaned_data.get('custom_days')
        
        # Validate custom days for custom actions
        if action in ['extend_custom', 'deduct_custom']:
            if not custom_days:
                raise forms.ValidationError('Custom days is required for this action.')
            if custom_days < 1 or custom_days > 365:
                raise forms.ValidationError('Custom days must be between 1 and 365.')
        
        return cleaned_data


class PaymentVerificationForm(forms.Form):
    """Form for admin payment verification"""
    
    ACTION_CHOICES = [
        ('verify', 'Verify Payment'),
        ('reject', 'Reject Payment'),
    ]
    
    action = forms.ChoiceField(
        choices=ACTION_CHOICES,
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'})
    )
    
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Optional notes about this verification'
        })
    )
    
    reason = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Required if rejecting: reason for rejection'
        }),
        help_text='Required when rejecting a payment'
    )
    
    def clean(self):
        cleaned_data = super().clean()
        action = cleaned_data.get('action')
        reason = cleaned_data.get('reason')
        
        if action == 'reject' and not reason:
            raise forms.ValidationError('Reason is required when rejecting a payment')
        
        return cleaned_data
    


class CourseSubscriptionSettingsForm(forms.ModelForm):
    """Form for managing course-specific subscription settings"""
    
    class Meta:
        model = CourseSubscriptionSettings
        fields = [
            'is_subscription_enabled',
            'beginner_price',
            'intermediate_price', 
            'advanced_price',
            'max_subscribers',
            'subscription_start_date',
            'subscription_end_date',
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
            'is_subscription_enabled': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'beginner_price': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 0,
                'step': '100'
            }),
            'intermediate_price': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 0,
                'step': '100'
            }),
            'advanced_price': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 0,
                'step': '100'
            }),
            'max_subscribers': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 1,
                'placeholder': 'No limit'
            }),
            'subscription_start_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
            'subscription_end_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
            'mtn_payment_number': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '*182*8*1#'
            }),
            'mtn_merchant_code': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Optional merchant code'
            }),
            'mtn_payment_instructions': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Instructions for students...'
            }),
            'default_grace_period_days': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 1,
                'max': 30
            }),
            'reminder_days_before': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 1,
                'max': 14
            }),
            'first_overdue_reminder_days': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 1,
                'max': 7
            }),
            'final_notice_days': forms.NumberInput(attrs={
                'class': 'form-control',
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
            'is_subscription_enabled': 'Enable Subscriptions',
            'beginner_price': 'Beginner Level Price (RWF)',
            'intermediate_price': 'Intermediate Level Price (RWF)',
            'advanced_price': 'Advanced Level Price (RWF)',
            'max_subscribers': 'Maximum Subscribers',
            'subscription_start_date': 'Subscription Start Date',
            'subscription_end_date': 'Subscription End Date',
            'mtn_payment_number': 'MTN Payment Number/USSD',
            'mtn_merchant_code': 'MTN Merchant Code',
            'mtn_payment_instructions': 'Payment Instructions',
            'default_grace_period_days': 'Grace Period (Days)',
            'reminder_days_before': 'Reminder Days Before Due',
            'first_overdue_reminder_days': 'First Overdue Notice (Days)',
            'final_notice_days': 'Final Notice (Days)',
            'auto_suspend_after_grace': 'Auto-suspend After Grace Period',
            'allow_partial_payments': 'Allow Partial Payments'
        }
        
        help_texts = {
            'is_subscription_enabled': 'Turn off to disable subscriptions for this course',
            'beginner_price': 'Monthly fee for beginner level students in this course',
            'intermediate_price': 'Monthly fee for intermediate level students in this course',
            'advanced_price': 'Monthly fee for advanced level students in this course',
            'max_subscribers': 'Leave empty for unlimited subscribers',
            'subscription_start_date': 'Date when subscriptions become available (leave empty for immediate)',
            'subscription_end_date': 'Date when subscriptions close (leave empty for no end date)',
            'mtn_payment_number': 'USSD code or number students should use for payments',
            'mtn_merchant_code': 'Your MTN Mobile Money merchant code if applicable',
            'mtn_payment_instructions': 'Clear step-by-step payment instructions for students',
            'default_grace_period_days': 'Days after due date before suspension',
            'reminder_days_before': 'Send reminder this many days before payment due',
            'first_overdue_reminder_days': 'Send first overdue notice this many days after due date',
            'final_notice_days': 'Send final notice this many days after due date',
            'auto_suspend_after_grace': 'Automatically suspend access when grace period expires',
            'allow_partial_payments': 'Allow students to make partial monthly payments'
        }
    
    def clean(self):
        cleaned_data = super().clean()
        
        # Validate pricing logic
        beginner_price = cleaned_data.get('beginner_price')
        intermediate_price = cleaned_data.get('intermediate_price')
        advanced_price = cleaned_data.get('advanced_price')
        
        # if beginner_price and intermediate_price and advanced_price:
        #     if intermediate_price < beginner_price:
        #         self.add_error('intermediate_price', 'Intermediate price should typically be higher than beginner price')
        #     if advanced_price < intermediate_price:
        #         self.add_error('advanced_price', 'Advanced price should typically be higher than intermediate price')
        
        # Validate date range
        start_date = cleaned_data.get('subscription_start_date')
        end_date = cleaned_data.get('subscription_end_date')
        
        if start_date and end_date and end_date <= start_date:
            self.add_error('subscription_end_date', 'End date must be after start date')
        
        # Validate reminder timing
        grace_period = cleaned_data.get('default_grace_period_days')
        final_notice = cleaned_data.get('final_notice_days')
        
        if grace_period and final_notice and final_notice >= grace_period:
            self.add_error('final_notice_days', 'Final notice should be sent before grace period expires')
        
        return cleaned_data


class GlobalSubscriptionSettingsForm(forms.ModelForm):
    """Form for managing global subscription settings (defaults)"""
    
    class Meta:
        model = SubscriptionSettings
        fields = [
            'enable_course_specific_settings',
            'default_beginner_price',
            'default_intermediate_price',
            'default_advanced_price',
            'default_mtn_payment_number',
            'default_mtn_merchant_code',
            'default_mtn_payment_instructions',
            'default_grace_period_days',
            'default_reminder_days_before',
            'default_first_overdue_reminder_days',
            'default_final_notice_days',
            'default_auto_suspend_after_grace',
            'default_allow_partial_payments'
        ]
        
        widgets = {
            'enable_course_specific_settings': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'default_beginner_price': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 0,
                'step': '100'
            }),
            'default_intermediate_price': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 0,
                'step': '100'
            }),
            'default_advanced_price': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 0,
                'step': '100'
            }),
            'default_mtn_payment_number': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '*182*8*1#'
            }),
            'default_mtn_merchant_code': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Optional merchant code'
            }),
            'default_mtn_payment_instructions': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3
            }),
            'default_grace_period_days': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 1,
                'max': 30
            }),
            'default_reminder_days_before': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 1,
                'max': 14
            }),
            'default_first_overdue_reminder_days': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 1,
                'max': 7
            }),
            'default_final_notice_days': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 3,
                'max': 14
            }),
            'default_auto_suspend_after_grace': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            }),
            'default_allow_partial_payments': forms.CheckboxInput(attrs={
                'class': 'form-check-input'
            })
        }
        
        labels = {
            'enable_course_specific_settings': 'Enable Course-Specific Settings',
            'default_beginner_price': 'Default Beginner Price (RWF)',
            'default_intermediate_price': 'Default Intermediate Price (RWF)',
            'default_advanced_price': 'Default Advanced Price (RWF)',
            'default_mtn_payment_number': 'Default MTN Payment Number',
            'default_mtn_merchant_code': 'Default MTN Merchant Code',
            'default_mtn_payment_instructions': 'Default Payment Instructions',
            'default_grace_period_days': 'Default Grace Period (Days)',
            'default_reminder_days_before': 'Default Reminder Days Before',
            'default_first_overdue_reminder_days': 'Default First Overdue Notice',
            'default_final_notice_days': 'Default Final Notice',
            'default_auto_suspend_after_grace': 'Default Auto-suspend Setting',
            'default_allow_partial_payments': 'Default Partial Payments Setting'
        }
        
        help_texts = {
            'enable_course_specific_settings': 'Allow courses to have individual subscription settings',
            'default_beginner_price': 'Default monthly fee for beginner level students',
            'default_intermediate_price': 'Default monthly fee for intermediate level students',
            'default_advanced_price': 'Default monthly fee for advanced level students',
            'default_mtn_payment_number': 'Default USSD code for payments',
            'default_mtn_merchant_code': 'Default MTN merchant code',
            'default_mtn_payment_instructions': 'Default payment instructions for all courses',
            'default_grace_period_days': 'Default grace period for all courses',
            'default_reminder_days_before': 'Default reminder timing for all courses',
            'default_first_overdue_reminder_days': 'Default first overdue notice timing',
            'default_final_notice_days': 'Default final notice timing',
            'default_auto_suspend_after_grace': 'Default auto-suspension setting',
            'default_allow_partial_payments': 'Default partial payment setting'
        }


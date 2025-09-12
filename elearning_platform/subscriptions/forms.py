from django import forms
from .models import MonthlyPayment, SubscriptionSettings, MonthlySubscription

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
            'reminder_days_before',
            'first_overdue_reminder_days',
            'final_notice_days',
            'auto_suspend_after_grace',
            'allow_partial_payments'
        ]
        widgets = {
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
            'default_grace_period_days': 'Default Grace Period (Days)',
            'reminder_days_before': 'Days Before Due Date to Send Reminder',
            'first_overdue_reminder_days': 'Days After Due Date for First Overdue Notice',
            'final_notice_days': 'Days After Due Date for Final Notice',
            'auto_suspend_after_grace': 'Automatically Suspend After Grace Period',
            'allow_partial_payments': 'Allow Partial Payments'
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
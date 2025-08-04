from django.contrib import admin
from .models import PaymentSettings

@admin.register(PaymentSettings)
class PaymentSettingsAdmin(admin.ModelAdmin):
    """Admin interface for Payment Settings"""
    
    fieldsets = (
        ('Basic Settings', {
            'fields': ('payment_title',)
        }),
        ('Bank Transfer Details', {
            'fields': ('bank_name', 'account_name', 'account_number', 'reference_format')
        }),
        ('MTN Mobile Money Details', {
            'fields': ('mtn_momo_code', 'mtn_momo_name')
        }),
    )
    
    list_display = ('payment_title', 'bank_name', 'mtn_momo_code', 'updated_at')
    
    def has_add_permission(self, request):
        # Only allow one PaymentSettings instance
        return not PaymentSettings.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        # Don't allow deletion of payment settings
        return False
from django.contrib import admin
from .models import EmailNotification

@admin.register(EmailNotification)
class EmailNotificationAdmin(admin.ModelAdmin):
    list_display = ('notification_type', 'recipient_type', 'recipient_email', 'sent_at', 'is_sent')
    list_filter = ('notification_type', 'recipient_type', 'is_sent', 'sent_at')
    search_fields = ('recipient_email', 'subject', 'message')
    readonly_fields = ('sent_at',)
    
    fieldsets = (
        ('Notification Details', {
            'fields': ('notification_type', 'recipient_type', 'recipient_email')
        }),
        ('Message Content', {
            'fields': ('subject', 'message')
        }),
        ('Status', {
            'fields': ('is_sent', 'sent_at', 'error_message')
        }),
    )

from django.contrib import admin

from .models import Newsletter, Subscriber


@admin.register(Subscriber)
class SubscriberAdmin(admin.ModelAdmin):
    list_display = ("email", "name", "is_active", "source", "subscribed_at")
    list_filter = ("is_active", "source")
    search_fields = ("email", "name")


@admin.register(Newsletter)
class NewsletterAdmin(admin.ModelAdmin):
    list_display = ("subject", "status", "sent_count", "failed_count", "sent_at", "created_by")
    list_filter = ("status",)
    readonly_fields = ("status", "sent_at", "sent_count", "failed_count", "created_by")

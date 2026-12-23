from django.contrib import admin

from .models import Partner


@admin.register(Partner)
class PartnerAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "status", "start_year", "end_year", "display_order", "is_visible")
    list_editable = ("display_order", "is_visible")
    list_filter = ("status", "category", "is_visible")
    search_fields = ("name", "description", "projects")

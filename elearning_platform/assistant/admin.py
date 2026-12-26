from django.contrib import admin

from .models import Usage


@admin.register(Usage)
class UsageAdmin(admin.ModelAdmin):
    list_display = ("key", "day", "count")
    list_filter = ("day",)
    search_fields = ("key",)

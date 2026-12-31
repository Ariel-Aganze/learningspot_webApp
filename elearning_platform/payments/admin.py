from django.contrib import admin

from .models import OnlinePayment


@admin.register(OnlinePayment)
class OnlinePaymentAdmin(admin.ModelAdmin):
    list_display = ("tx_ref", "user", "course", "purpose", "amount", "status", "provider", "payment_type", "created_at", "fulfilled_at")
    list_filter = ("status", "purpose", "provider")
    search_fields = ("tx_ref", "order_tracking_id", "confirmation_code", "transaction_id", "user__username", "user__email", "course__title")
    readonly_fields = [f.name for f in OnlinePayment._meta.fields]

    def has_add_permission(self, request):
        return False

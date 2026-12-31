import uuid

from django.conf import settings
from django.db import models


def new_reference():
    return f"LS-{uuid.uuid4().hex[:20].upper()}"


class OnlinePayment(models.Model):
    """One online checkout (Pesapal or Flutterwave). Access is granted only after the
    transaction is verified with the provider's API (never from the redirect alone)."""

    REGISTRATION = "registration"
    RENEWAL = "renewal"
    MONTHLY = "monthly"
    PURPOSES = [
        (REGISTRATION, "Registration fee / course price"),
        (RENEWAL, "Self-paced course renewal"),
        (MONTHLY, "Monthly fee"),
    ]
    PENDING, SUCCESSFUL, FAILED, CANCELLED = "pending", "successful", "failed", "cancelled"
    STATUSES = [(PENDING, "Pending"), (SUCCESSFUL, "Successful"), (FAILED, "Failed"), (CANCELLED, "Cancelled")]

    tx_ref = models.CharField(max_length=40, unique=True, default=new_reference, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="online_payments")
    purpose = models.CharField(max_length=20, choices=PURPOSES)
    course = models.ForeignKey("courses.Course", on_delete=models.PROTECT, related_name="online_payments")
    monthly_payment = models.ForeignKey("subscriptions.MonthlyPayment", on_delete=models.SET_NULL,
                                        null=True, blank=True, related_name="online_payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default="RWF")
    status = models.CharField(max_length=10, choices=STATUSES, default=PENDING, db_index=True)

    provider = models.CharField(max_length=20, blank=True, help_text="pesapal or flutterwave")
    order_tracking_id = models.CharField(max_length=100, blank=True, db_index=True,
                                         help_text="The provider's id for the checkout")

    # From the provider, after verification
    transaction_id = models.CharField(max_length=100, blank=True)
    confirmation_code = models.CharField(max_length=100, blank=True)
    payment_type = models.CharField(max_length=60, blank=True)
    amount_charged = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    fulfilled_at = models.DateTimeField(null=True, blank=True, help_text="When access was granted")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.tx_ref} · {self.user} · {self.get_purpose_display()} · {self.status}"

    @property
    def method_label(self):
        known = {"mobilemoneyrw": "Mobile Money", "mobilemoneyrwanda": "Mobile Money", "card": "Card"}
        return known.get(self.payment_type.lower(), self.payment_type.replace("_", " ") or "Online")


class PesapalIPN(models.Model):
    """The notification URL registered with Pesapal (registered once per URL and environment)."""
    environment = models.CharField(max_length=10)
    url = models.URLField()
    ipn_id = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("environment", "url")

    def __str__(self):
        return f"{self.environment}: {self.url}"

"""Start online payments and give access once Flutterwave confirms them."""
import logging
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from . import gateway
from .models import OnlinePayment

logger = logging.getLogger(__name__)


# --- What a student owes -----------------------------------------------------

def course_payment_purpose(student, course):
    """REGISTRATION, RENEWAL, or None when there's nothing to pay online for this course."""
    from accounts.models import PaymentProof
    from courses.selfpaced import deadline_expired

    if not course.is_active or course.is_organization_program or not course.charge_registration_fee:
        return None
    if not course.placement_test_price or course.placement_test_price <= 0:
        return None
    if course.is_self_paced and deadline_expired(student, course):
        return OnlinePayment.RENEWAL
    if PaymentProof.objects.filter(user=student, course=course, status="approved").exists():
        return None
    return OnlinePayment.REGISTRATION


def monthly_payment_due(subscription):
    """The MonthlyPayment that can be paid online now, or None."""
    from subscriptions.utils import create_monthly_payment

    if subscription.is_organization_student:
        return None
    if subscription.status not in ("pending_payment", "grace_period", "active"):
        return None
    payment = create_monthly_payment(subscription, timezone.now().date().replace(day=1))
    if not payment or payment.status != "pending" or payment.payment_proof:
        return None
    return payment


def start(user, purpose, course, amount, monthly_payment=None):
    return OnlinePayment.objects.create(
        user=user, purpose=purpose, course=course, monthly_payment=monthly_payment,
        amount=Decimal(amount).quantize(Decimal("1")), currency=_currency(),
    )


def _currency():
    from django.conf import settings
    return getattr(settings, "PAYMENT_CURRENCY", "RWF") or "RWF"


# --- Confirming a payment ----------------------------------------------------

def confirm(tx_ref):
    """Verify the transaction with Flutterwave and grant access if it's paid.

    Safe to call many times (redirect, webhook, retries): access is granted once.
    Returns the OnlinePayment, or None if the reference is unknown.
    """
    payment = OnlinePayment.objects.filter(tx_ref=tx_ref).first()
    if payment is None:
        return None
    if payment.fulfilled_at:
        return payment

    data = gateway.verify(payment)
    ok, reason = gateway.check(payment, data)

    with transaction.atomic():
        payment = OnlinePayment.objects.select_for_update().get(pk=payment.pk)
        if payment.fulfilled_at:
            return payment
        if data:
            payment.transaction_id = data["transaction_id"][:100]
            payment.confirmation_code = data["confirmation_code"][:100]
            payment.payment_type = data["method"][:60]
            payment.amount_charged = data["charged"] if data["charged"] is not None else data["amount"]
        if not ok:
            status = (data or {}).get("status")
            if status in ("failed", "cancelled", "reversed"):
                payment.status = OnlinePayment.CANCELLED if status == "cancelled" else OnlinePayment.FAILED
            payment.failure_reason = reason[:255]
            payment.save()
            if data and status == "successful":
                # Paid, but not the right amount/currency: an admin must look at it.
                logger.error("Flutterwave payment %s needs review: %s", payment.tx_ref, reason)
            return payment

        payment.status = OnlinePayment.SUCCESSFUL
        payment.failure_reason = ""
        payment.paid_at = payment.paid_at or timezone.now()
        payment.save()
        _grant(payment)
        payment.fulfilled_at = timezone.now()
        payment.save(update_fields=["fulfilled_at"])
        transaction.on_commit(lambda: _notify(payment))
    return payment


def mark_cancelled(payment):
    if payment.status == OnlinePayment.PENDING:
        payment.status = OnlinePayment.CANCELLED
        payment.save(update_fields=["status"])


def _grant(payment):
    if payment.purpose == OnlinePayment.MONTHLY:
        monthly = payment.monthly_payment
        if monthly and monthly.status != "verified":
            monthly.amount_paid = payment.amount
            monthly.payment_reference = (payment.confirmation_code or payment.tx_ref)[:100]
            monthly.payment_method = f"{payment.provider.title() or 'Online'} ({payment.method_label})"[:50]
            monthly.save()
            monthly.verify_payment(None, f"Paid online, reference {payment.tx_ref}")
        return

    from accounts.models import PaymentProof
    from courses.enrollment import complete_registration

    PaymentProof.objects.create(user=payment.user, course=payment.course, status="approved",
                                processed_at=timezone.now())
    complete_registration(payment.user, payment.course, amount=payment.amount)


def _notify(payment):
    """Emails after a payment; never break the payment for an email problem."""
    if payment.purpose == OnlinePayment.MONTHLY:
        return
    try:
        from notifications.admin_notifications import course_enrollment_notification
        course_enrollment_notification(payment.user, payment.course)
    except Exception:
        logger.exception("Enrollment notification failed for %s", payment.tx_ref)
    try:
        from accounts.models import PaymentProof
        from notifications.student_notifications import payment_status_notification
        from notifications.teacher_notifications import payment_approval_teacher_notification
        proof = PaymentProof.objects.filter(user=payment.user, course=payment.course,
                                            status="approved").order_by("-submitted_at").first()
        if proof:
            payment_status_notification(proof)
            payment_approval_teacher_notification(proof)
    except Exception:
        logger.exception("Payment notification failed for %s", payment.tx_ref)

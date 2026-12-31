import hmac
import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import gateway, services
from .models import OnlinePayment

logger = logging.getLogger(__name__)


def _checkout(request, payment, title, back_url):
    if not request.user.email:
        messages.error(request, "Please add an email address to your profile before paying online.")
        return redirect(back_url)
    callback = request.build_absolute_uri(reverse("payments:callback"))
    try:
        link = gateway.create_checkout(payment, callback, title, request=request)
    except gateway.PaymentError as error:
        payment.status = OnlinePayment.FAILED
        payment.failure_reason = "Checkout could not be started"
        payment.save(update_fields=["status", "failure_reason"])
        messages.error(request, error.user_message)
        return redirect(back_url)
    return redirect(link)


@login_required
@require_POST
def pay_course(request, course_id):
    from courses.models import Course

    course = get_object_or_404(Course, id=course_id, is_active=True)
    back = reverse("course_detail", args=[course.slug])
    if not gateway.is_configured():
        return redirect("course_enroll", course_id=course.id)
    purpose = services.course_payment_purpose(request.user, course)
    if purpose is None:
        messages.info(request, "There's nothing to pay for this course.")
        return redirect(back)
    payment = services.start(request.user, purpose, course, course.placement_test_price)
    label = "renewal" if purpose == OnlinePayment.RENEWAL else ("course" if course.is_self_paced else "registration fee")
    return _checkout(request, payment, f"{course.title} {label}", back)


@login_required
@require_POST
def pay_monthly(request, subscription_id):
    from subscriptions.models import MonthlySubscription

    subscription = get_object_or_404(MonthlySubscription, id=subscription_id, student=request.user)
    back = reverse("subscriptions:detail", args=[subscription.id])
    if not gateway.is_configured():
        return redirect("subscriptions:make_payment", subscription_id=subscription.id)
    monthly = services.monthly_payment_due(subscription)
    if monthly is None:
        messages.info(request, "There's no monthly payment to make right now.")
        return redirect(back)
    payment = services.start(request.user, OnlinePayment.MONTHLY, subscription.course,
                             subscription.monthly_price, monthly_payment=monthly)
    return _checkout(request, payment, f"{subscription.course.title} monthly fee", back)


@login_required
def callback(request):
    """The provider sends the student back here. We always re-check with the provider."""
    tx_ref = request.GET.get("tx_ref") or request.GET.get("OrderMerchantReference", "")
    payment = OnlinePayment.objects.filter(tx_ref=tx_ref, user=request.user).first()
    if payment is None:
        messages.error(request, "We couldn't find that payment.")
        return redirect("student_dashboard")

    payment = services.confirm(tx_ref)
    if payment.fulfilled_at:
        return _after_success(request, payment)
    if request.GET.get("status") == "cancelled" or request.GET.get("cancelled"):
        services.mark_cancelled(payment)
        messages.info(request, "Payment cancelled. You haven't been charged.")
    elif payment.status == OnlinePayment.PENDING:
        messages.info(request, "Your payment is still being confirmed. This page will update; you'll get access as soon as it's confirmed.")
        return redirect("payments:status", tx_ref=payment.tx_ref)
    else:
        messages.error(request, "The payment didn't go through. You haven't been given access; please try again.")
    return redirect(_back_url(payment))


@login_required
def status(request, tx_ref):
    """A waiting page for payments Flutterwave hasn't confirmed yet (e.g. Mobile Money still pending)."""
    payment = get_object_or_404(OnlinePayment, tx_ref=tx_ref, user=request.user)
    if not payment.fulfilled_at and payment.status == OnlinePayment.PENDING:
        payment = services.confirm(tx_ref)
    if payment.fulfilled_at:
        return _after_success(request, payment)
    return render(request, "payments/status.html", {"payment": payment, "back_url": _back_url(payment)})


def _after_success(request, payment):
    if payment.purpose == OnlinePayment.MONTHLY:
        messages.success(request, f"Payment received — thank you! Your {payment.course.title} subscription is active.")
        if payment.monthly_payment:
            return redirect("subscriptions:detail", subscription_id=payment.monthly_payment.subscription_id)
        return redirect("subscriptions:dashboard")
    from courses.enrollment import next_step
    url_name, kwargs, message = next_step(payment.user, payment.course)
    messages.success(request, f"Payment received — thank you! {message}")
    return redirect(url_name, **kwargs)


def _back_url(payment):
    if payment.purpose == OnlinePayment.MONTHLY and payment.monthly_payment:
        return reverse("subscriptions:detail", args=[payment.monthly_payment.subscription_id])
    return reverse("course_detail", args=[payment.course.slug])


@csrf_exempt
@require_POST
def webhook(request):
    """Flutterwave's server-to-server notice. Checked with the secret hash, then re-verified."""
    expected = getattr(settings, "FLUTTERWAVE_WEBHOOK_HASH", "")
    received = request.headers.get("verif-hash", "")
    if not expected or not hmac.compare_digest(received.encode(), expected.encode()):
        return HttpResponse(status=401)
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponseBadRequest()
    tx_ref = ((body.get("data") or {}).get("tx_ref") or body.get("txRef") or "")[:40]
    if tx_ref:
        try:
            services.confirm(tx_ref)
        except Exception:
            logger.exception("Webhook processing failed for %s", tx_ref)
            return HttpResponse(status=500)  # Flutterwave retries later
    return HttpResponse(status=200)


@csrf_exempt
def pesapal_ipn(request):
    """Pesapal's notice that a payment changed. It carries no result, so we ask Pesapal for the status."""
    data = request.GET if request.method == "GET" else _json_or_post(request)
    tracking = (data.get("OrderTrackingId") or "")[:100]
    reference = (data.get("OrderMerchantReference") or "")[:40]
    kind = data.get("OrderNotificationType") or "IPNCHANGE"
    status = 200
    payment = OnlinePayment.objects.filter(tx_ref=reference, order_tracking_id=tracking).first() if tracking else None
    if payment:
        try:
            services.confirm(payment.tx_ref)
        except Exception:
            logger.exception("Pesapal IPN processing failed for %s", reference)
            status = 500
    return JsonResponse({"orderNotificationType": kind, "orderTrackingId": tracking,
                         "orderMerchantReference": reference, "status": status})


def _json_or_post(request):
    try:
        return json.loads(request.body or b"{}")
    except ValueError:
        return request.POST


def _is_admin(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser)


@login_required
@user_passes_test(_is_admin)
def admin_list(request):
    payments = OnlinePayment.objects.select_related("user", "course")
    status_filter = request.GET.get("status", "")
    if status_filter in dict(OnlinePayment.STATUSES):
        payments = payments.filter(status=status_filter)
    search = request.GET.get("q", "").strip()
    if search:
        payments = payments.filter(Q(tx_ref__icontains=search) | Q(user__username__icontains=search)
                                   | Q(user__email__icontains=search) | Q(user__first_name__icontains=search)
                                   | Q(user__last_name__icontains=search) | Q(course__title__icontains=search))
    totals = OnlinePayment.objects.aggregate(
        received=Sum("amount", filter=Q(status=OnlinePayment.SUCCESSFUL)),
        count_ok=Count("id", filter=Q(status=OnlinePayment.SUCCESSFUL)),
        review=Count("id", filter=Q(status=OnlinePayment.PENDING) & ~Q(failure_reason="")),
    )
    page = Paginator(payments, 30).get_page(request.GET.get("page"))
    return render(request, "payments/admin_list.html", {
        "page": page, "totals": totals, "status_filter": status_filter, "search": search,
        "statuses": OnlinePayment.STATUSES, "configured": gateway.is_configured(), "provider": gateway.provider(),
    })


@login_required
@user_passes_test(_is_admin)
@require_POST
def admin_recheck(request, payment_id):
    payment = get_object_or_404(OnlinePayment, id=payment_id)
    payment = services.confirm(payment.tx_ref)
    if payment.fulfilled_at:
        messages.success(request, f"{payment.tx_ref} is paid and access is granted.")
    else:
        messages.warning(request, f"{payment.tx_ref} is not confirmed: {payment.failure_reason or payment.get_status_display()}.")
    return redirect("payments:admin_list")

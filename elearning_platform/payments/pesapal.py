"""Pesapal API 3.0: hosted payment page (Mobile Money and cards) and status checks.

Docs: https://developer.pesapal.com. Sandbox test keys are published there.
"""
import logging
from datetime import timedelta

import requests
from django.conf import settings
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from .gateway import PaymentError, result, to_decimal

logger = logging.getLogger(__name__)

BASE = {
    "sandbox": "https://cybqa.pesapal.com/pesapalv3",
    "live": "https://pay.pesapal.com/v3",
}
STATUS = {1: "successful", 2: "failed", 3: "reversed"}  # 0 = not paid (yet)


def environment():
    return "live" if getattr(settings, "PESAPAL_ENV", "sandbox") == "live" else "sandbox"


def _url(path):
    return BASE[environment()] + path


def _post(path, payload, token=None):
    return _request("POST", path, json=payload, token=token)


def _request(method, path, token=None, strict=True, **kwargs):
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = requests.request(method, _url(path), headers=headers, timeout=20, **kwargs)
    except requests.RequestException:
        logger.exception("Pesapal %s %s failed", method, path)
        raise PaymentError()
    try:
        body = response.json()
    except ValueError:
        body = {}
    # Pesapal often answers HTTP 200 with "status": "500" and an error object.
    failed = str(body.get("status", "200")) != "200" or body.get("error")
    if response.status_code >= 400 or (strict and failed):
        error = body.get("error") or {}
        logger.warning("Pesapal %s %s -> %s %s %s", method, path, response.status_code,
                       error.get("code") if isinstance(error, dict) else error,
                       error.get("message") if isinstance(error, dict) else "")
        raise PaymentError()
    return body


def token():
    key = f"pesapal-token:{environment()}:{settings.PESAPAL_CONSUMER_KEY[:8]}"
    cached = cache.get(key)
    if cached:
        return cached
    body = _post("/api/Auth/RequestToken", {
        "consumer_key": settings.PESAPAL_CONSUMER_KEY,
        "consumer_secret": settings.PESAPAL_CONSUMER_SECRET,
    })
    value = body.get("token")
    if not value:
        raise PaymentError()
    cache.set(key, value, 240)  # tokens last at most 5 minutes
    return value


LOCAL_HOSTS = ("://127.0.0.1", "://localhost", "://0.0.0.0", "://[::1]")


def _is_public(url):
    return url.startswith("https://") or (url.startswith("http://") and not any(h in url for h in LOCAL_HOSTS))


def ipn_url(request=None):
    """Where Pesapal sends payment notifications. Pesapal only accepts public addresses."""
    path = reverse("payments:pesapal_ipn")
    candidates = [getattr(settings, "PESAPAL_IPN_URL", "")]
    if request is not None:
        candidates.append(request.build_absolute_uri(path))
    candidates.append(getattr(settings, "SITE_URL", "").rstrip("/") + path)
    for url in candidates:
        if url and _is_public(url):
            return url
    if environment() == "sandbox":
        # Testing on a laptop: notices can't reach it anyway. The return page
        # checks the payment status itself, so payments still complete.
        return "https://example.com/learningspot-pesapal-ipn"
    raise PaymentError()


def notification_id(request=None):
    """The ipn_id for our notification URL, registering it with Pesapal the first time."""
    from .models import PesapalIPN

    if getattr(settings, "PESAPAL_IPN_ID", ""):
        return settings.PESAPAL_IPN_ID
    url = ipn_url(request)
    saved = PesapalIPN.objects.filter(environment=environment(), url=url).first()
    if saved:
        return saved.ipn_id
    body = _post("/api/URLSetup/RegisterIPN", {"url": url, "ipn_notification_type": "GET"}, token=token())
    ipn_id = body.get("ipn_id")
    if not ipn_id:
        raise PaymentError()
    PesapalIPN.objects.get_or_create(environment=environment(), url=url, defaults={"ipn_id": ipn_id})
    return ipn_id


def create_checkout(payment, callback_url, title, request=None):
    user = payment.user
    first, last = (user.first_name or user.username), (user.last_name or "")
    billing = {"email_address": user.email, "first_name": first[:50], "last_name": last[:50],
               "country_code": "RW"}
    if getattr(user, "phone_number", ""):
        billing["phone_number"] = str(user.phone_number)
    payload = {
        "id": payment.tx_ref,
        "currency": payment.currency,
        "amount": int(payment.amount) if payment.amount == int(payment.amount) else float(payment.amount),
        "description": title[:100],
        "callback_url": callback_url,
        "cancellation_url": callback_url + ("&" if "?" in callback_url else "?") + f"cancelled=1&OrderMerchantReference={payment.tx_ref}",
        "notification_id": notification_id(request),
        "billing_address": billing,
    }
    body = _post("/api/Transactions/SubmitOrderRequest", payload, token=token())
    link, tracking = body.get("redirect_url"), body.get("order_tracking_id")
    if not link or not tracking:
        raise PaymentError()
    payment.order_tracking_id = tracking
    payment.save(update_fields=["order_tracking_id"])
    return link


def verify(payment):
    if not payment.order_tracking_id:
        return None
    try:
        body = _request("GET", "/api/Transactions/GetTransactionStatus",
                        params={"orderTrackingId": payment.order_tracking_id}, token=token(), strict=False)
    except PaymentError:
        return None
    try:
        code = int(body.get("status_code"))
    except (TypeError, ValueError):
        code = 0
    status = STATUS.get(code, "pending")
    if code == 0 and payment.created_at and timezone.now() - payment.created_at > timedelta(hours=2):
        status = "failed"  # abandoned checkout
    return result(
        status=status,
        reference=body.get("merchant_reference"),
        amount=to_decimal(body.get("amount")),
        currency=body.get("currency"),
        method=body.get("payment_method") or "",
        transaction_id=payment.order_tracking_id,
        confirmation_code=body.get("confirmation_code") or "",
    )

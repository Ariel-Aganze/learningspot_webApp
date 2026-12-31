"""Flutterwave v3 hosted checkout ("Standard") and transaction verification."""
import logging

import requests
from django.conf import settings

from .gateway import PaymentError, result, to_decimal

logger = logging.getLogger(__name__)

API = "https://api.flutterwave.com/v3"


def _headers():
    return {"Authorization": f"Bearer {settings.FLUTTERWAVE_SECRET_KEY}", "Content-Type": "application/json"}


def _call(method, path, **kwargs):
    try:
        response = requests.request(method, API + path, headers=_headers(), timeout=20, **kwargs)
    except requests.RequestException:
        logger.exception("Flutterwave %s %s failed", method, path)
        raise PaymentError()
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code >= 400 or body.get("status") != "success":
        logger.warning("Flutterwave %s %s -> %s %s", method, path, response.status_code, body.get("message"))
        raise PaymentError()
    return body.get("data") or {}


def create_checkout(payment, redirect_url, title, request=None, description=""):
    """Start a hosted checkout and return the link to send the student to."""
    user = payment.user
    payload = {
        "tx_ref": payment.tx_ref,
        "amount": int(payment.amount) if payment.amount == int(payment.amount) else str(payment.amount),
        "currency": payment.currency,
        "redirect_url": redirect_url,
        "customer": {
            "email": user.email,
            "name": user.get_full_name() or user.username,
        },
        "customizations": {
            "title": "LearningSpot",
            "description": (description or title)[:100],
        },
        "meta": {"purpose": payment.purpose, "course_id": payment.course_id, "user_id": user.id},
        "configuration": {"session_duration": 30},
    }
    phone = getattr(user, "phone_number", "")
    if phone:
        payload["customer"]["phone_number"] = str(phone)
    logo = getattr(settings, "FLUTTERWAVE_LOGO_URL", "")
    if logo:
        payload["customizations"]["logo"] = logo
    options = getattr(settings, "FLUTTERWAVE_PAYMENT_OPTIONS", "")
    if options:
        payload["payment_options"] = options
    link = _call("POST", "/payments", json=payload).get("link")
    if not link:
        raise PaymentError()
    return link


def verify(payment):
    """Look the transaction up on Flutterwave by our reference (None if not found or unreachable)."""
    try:
        data = _call("GET", "/transactions/verify_by_reference", params={"tx_ref": payment.tx_ref})
    except PaymentError:
        return None
    if not data:
        return None
    status = data.get("status") or "pending"
    if status not in ("successful", "failed", "cancelled"):
        status = "pending"
    return result(
        status=status,
        reference=data.get("tx_ref"),
        amount=to_decimal(data.get("amount")),
        currency=data.get("currency"),
        method=data.get("payment_type") or "",
        transaction_id=data.get("id") or "",
        confirmation_code=data.get("flw_ref") or "",
        charged=to_decimal(data.get("charged_amount")),
    )

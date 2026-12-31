"""Which payment provider is used, and the checks shared by all of them.

Pesapal is used when its keys are set, otherwise Flutterwave when its key is
set. Without either, students keep the old "upload a screenshot" flow.
"""
from decimal import Decimal, InvalidOperation

from django.conf import settings


class PaymentError(Exception):
    """Something went wrong talking to the provider; the message is safe to show."""

    def __init__(self, user_message="We couldn't reach the payment service. Please try again in a moment."):
        super().__init__(user_message)
        self.user_message = user_message


def provider():
    if getattr(settings, "PESAPAL_CONSUMER_KEY", "") and getattr(settings, "PESAPAL_CONSUMER_SECRET", ""):
        return "pesapal"
    if getattr(settings, "FLUTTERWAVE_SECRET_KEY", ""):
        return "flutterwave"
    return None


def is_configured():
    return provider() is not None


def _module(name=None):
    name = name or provider()
    if name == "pesapal":
        from . import pesapal
        return pesapal
    if name == "flutterwave":
        from . import flutterwave
        return flutterwave
    raise PaymentError("Online payments aren't switched on.")


def create_checkout(payment, callback_url, title, request=None):
    """Start a checkout and return the payment page link. Saves the provider on the payment."""
    module = _module()
    payment.provider = provider()
    payment.save(update_fields=["provider"])
    return module.create_checkout(payment, callback_url, title, request=request)


def verify(payment):
    """Ask the provider about this payment. Returns a dict (see `result`) or None if unknown/unreachable."""
    return _module(payment.provider or provider()).verify(payment)


def result(status, reference, amount, currency, method="", transaction_id="", confirmation_code="", charged=None):
    """The common shape every provider's verify() returns. status: successful, pending, failed, cancelled, reversed."""
    return {"status": status, "reference": reference or "", "amount": amount, "currency": (currency or "").upper(),
            "method": method or "", "transaction_id": str(transaction_id or ""),
            "confirmation_code": confirmation_code or "", "charged": charged}


def to_decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def check(payment, data):
    """(ok, reason): is this verified transaction a full, successful payment for `payment`?"""
    if not data:
        return False, "Transaction not found"
    if data["reference"] != payment.tx_ref:
        return False, "Reference does not match"
    if data["status"] != "successful":
        return False, f"Status is {data['status'] or 'unknown'}"
    if data["currency"] != payment.currency.upper():
        return False, f"Paid in {data['currency']} instead of {payment.currency}"
    if data["amount"] is None:
        return False, "Amount missing"
    if data["amount"] < payment.amount:
        return False, f"Paid {data['amount']:.0f} instead of {payment.amount:.0f}"
    return True, ""

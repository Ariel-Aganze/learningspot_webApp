def online_payments(request):
    from .gateway import provider
    name = provider()
    from django.conf import settings
    test_mode = name == "pesapal" and getattr(settings, "PESAPAL_ENV", "sandbox") != "live"
    return {"online_payments": name is not None, "payment_provider": (name or "").title(),
            "payment_test_mode": test_mode}

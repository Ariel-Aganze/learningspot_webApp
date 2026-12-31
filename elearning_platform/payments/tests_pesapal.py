"""Online payments with Pesapal API 3.0 (Pesapal is faked; nothing leaves the machine)."""
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import CourseApproval, PaymentProof, User
from courses.models import Course
from subscriptions.utils import create_subscription_after_placement_test

from .models import OnlinePayment, PesapalIPN

KEYS = dict(PESAPAL_CONSUMER_KEY="test-key", PESAPAL_CONSUMER_SECRET="test-secret", PESAPAL_ENV="sandbox",
            PESAPAL_IPN_ID="", PESAPAL_IPN_URL="", PAYMENT_CURRENCY="RWF", FLUTTERWAVE_SECRET_KEY="ignored")
BASE = "https://cybqa.pesapal.com/pesapalv3"


class Response:
    def __init__(self, status_code, body):
        self.status_code, self._body = status_code, body

    def json(self):
        return self._body


class FakePesapal:
    def __init__(self):
        self.orders = {}      # order_tracking_id -> submitted payload
        self.status = {}      # order_tracking_id -> status response
        self.ipns = []
        self.token_requests = 0

    def pay(self, payment, code=1, amount=None, currency="RWF", method="MTN Mobile Money"):
        self.status[payment.order_tracking_id] = {
            "payment_method": method, "amount": float(payment.amount if amount is None else amount),
            "currency": currency, "status_code": code, "confirmation_code": "CONF123",
            "merchant_reference": payment.tx_ref, "payment_status_description": {1: "Completed", 2: "Failed"}.get(code, "INVALID"),
            "error": {"error_type": None, "code": None, "message": None}, "status": "200",
        }

    def __call__(self, method, url, headers=None, json=None, params=None, timeout=None):
        assert url.startswith(BASE), url
        path = url[len(BASE):]
        if path == "/api/Auth/RequestToken":
            self.token_requests += 1
            if json["consumer_key"] != "test-key":
                return Response(200, {"error": {"code": "invalid_consumer_key_or_secret_provided"}, "status": "500"})
            return Response(200, {"token": "TOKEN", "expiryDate": "2030-01-01T00:00:00Z", "status": "200"})
        assert headers["Authorization"] == "Bearer TOKEN"
        if path == "/api/URLSetup/RegisterIPN":
            self.ipns.append(json)
            return Response(200, {"ipn_id": f"IPN-{len(self.ipns)}", "url": json["url"], "status": "200"})
        if path == "/api/Transactions/SubmitOrderRequest":
            tracking = f"TRK-{len(self.orders) + 1}"
            self.orders[tracking] = json
            return Response(200, {"order_tracking_id": tracking, "merchant_reference": json["id"],
                                  "redirect_url": f"https://cybqa.pesapal.com/pesapaliframe/Pay?OrderTrackingId={tracking}",
                                  "status": "200"})
        if path == "/api/Transactions/GetTransactionStatus":
            data = self.status.get(params["orderTrackingId"])
            if data is None:   # not paid yet: Pesapal answers status_code 0 with an error message
                return Response(200, {"status_code": 0, "payment_status_description": "INVALID",
                                      "error": {"message": "Pending Payment"}, "status": "500"})
            return Response(200, data)
        raise AssertionError(f"Unexpected call {method} {url}")


@override_settings(**KEYS)
class PesapalTests(TestCase):
    def setUp(self):
        cache.clear()
        self.pp = FakePesapal()
        patcher = mock.patch("payments.pesapal.requests.request", self.pp)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.student = User.objects.create_user("stu", email="stu@example.com", password="pw", user_type="student",
                                                first_name="Stu", last_name="Dent", phone_number="0780000000")
        self.course = Course.objects.create(title="English", description="d", charge_registration_fee=True,
                                            placement_test_price=Decimal("5000"), has_placement_test=False,
                                            charge_monthly_fee=False)
        self.client.force_login(self.student)

    def start(self):
        response = self.client.post(reverse("payments:pay_course", args=[self.course.id]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("https://cybqa.pesapal.com/pesapaliframe/Pay"))
        return OnlinePayment.objects.latest("id")

    def come_back(self, payment):
        return self.client.get(reverse("payments:callback"), {
            "OrderTrackingId": payment.order_tracking_id, "OrderMerchantReference": payment.tx_ref,
            "OrderNotificationType": "CALLBACKURL"})

    def test_pesapal_is_used_when_its_keys_are_set(self):
        page = self.client.get(reverse("course_enroll", args=[self.course.id]))
        self.assertContains(page, "Pesapal")
        self.assertContains(page, "Test mode")

    def test_order_is_submitted_correctly(self):
        payment = self.start()
        self.assertEqual(payment.provider, "pesapal")
        order = self.pp.orders[payment.order_tracking_id]
        self.assertEqual(order["id"], payment.tx_ref)
        self.assertEqual(order["amount"], 5000)
        self.assertEqual(order["currency"], "RWF")
        self.assertEqual(order["notification_id"], "IPN-1")
        self.assertTrue(order["callback_url"].endswith(reverse("payments:callback")))
        self.assertEqual(order["billing_address"]["email_address"], "stu@example.com")
        self.assertEqual(order["billing_address"]["phone_number"], "0780000000")
        self.assertEqual(self.pp.ipns[0]["url"], "http://testserver/payments/webhook/pesapal/")
        # The notification id is saved and the token reused for the next checkout.
        self.client.post(reverse("payments:pay_course", args=[self.course.id]))
        self.assertEqual(len(self.pp.ipns), 1)
        self.assertEqual(PesapalIPN.objects.count(), 1)
        self.assertEqual(self.pp.token_requests, 1)

    @override_settings(SITE_URL="http://127.0.0.1:8000", ALLOWED_HOSTS=["127.0.0.1", "testserver"])
    def test_laptop_uses_a_placeholder_in_sandbox_only(self):
        self.client.post(reverse("payments:pay_course", args=[self.course.id]), HTTP_HOST="127.0.0.1:8000")
        self.assertEqual(self.pp.ipns[0]["url"], "https://example.com/learningspot-pesapal-ipn")
        with self.settings(PESAPAL_ENV="live"):
            cache.clear()
            self.client.post(reverse("payments:pay_course", args=[self.course.id]), HTTP_HOST="127.0.0.1:8000")
        self.assertEqual(len(self.pp.ipns), 1)   # live never registers a fake address

    @override_settings(PESAPAL_IPN_URL="https://www.example.org/payments/webhook/pesapal/")
    def test_public_notification_url_is_registered(self):
        self.start()
        self.assertEqual(self.pp.ipns[0]["url"], "https://www.example.org/payments/webhook/pesapal/")
        self.assertEqual(self.pp.ipns[0]["ipn_notification_type"], "GET")

    def test_completed_payment_gives_access(self):
        payment = self.start()
        self.pp.pay(payment)
        self.come_back(payment)
        payment.refresh_from_db()
        self.assertIsNotNone(payment.fulfilled_at)
        self.assertEqual(payment.confirmation_code, "CONF123")
        self.assertEqual(payment.payment_type, "MTN Mobile Money")
        self.assertTrue(CourseApproval.objects.get(student=self.student, course=self.course).is_placement_test_paid)
        self.assertEqual(PaymentProof.objects.filter(user=self.student, status="approved").count(), 1)

    def test_not_paid_yet_waits(self):
        payment = self.start()
        response = self.come_back(payment)
        self.assertRedirects(response, reverse("payments:status", args=[payment.tx_ref]),
                             fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("payments:status", args=[payment.tx_ref])), "Confirming")
        self.pp.pay(payment)
        self.client.get(reverse("payments:status", args=[payment.tx_ref]))
        self.assertTrue(CourseApproval.objects.filter(student=self.student, is_placement_test_paid=True).exists())

    def test_failed_and_short_payments_give_no_access(self):
        payment = self.start()
        self.pp.pay(payment, code=2)
        self.come_back(payment)
        payment.refresh_from_db()
        self.assertEqual(payment.status, OnlinePayment.FAILED)
        second = self.start()
        self.pp.pay(second, amount=100)
        self.come_back(second)
        second.refresh_from_db()
        self.assertIsNone(second.fulfilled_at)
        self.assertIn("Paid 100", second.failure_reason)
        self.assertFalse(CourseApproval.objects.exists())

    def test_cancel_link(self):
        payment = self.start()
        order = self.pp.orders[payment.order_tracking_id]
        response = self.client.get(order["cancellation_url"].split("testserver")[-1])
        self.assertRedirects(response, reverse("course_detail", args=[self.course.slug]),
                             fetch_redirect_response=False)
        payment.refresh_from_db()
        self.assertEqual(payment.status, OnlinePayment.CANCELLED)

    def test_ipn_rechecks_and_answers_in_pesapals_format(self):
        payment = self.start()
        self.client.logout()
        params = {"OrderTrackingId": payment.order_tracking_id, "OrderMerchantReference": payment.tx_ref,
                  "OrderNotificationType": "IPNCHANGE"}
        # Notice before payment: nothing happens.
        response = self.client.get(reverse("payments:pesapal_ipn"), params)
        self.assertEqual(response.json(), {"orderNotificationType": "IPNCHANGE",
                                           "orderTrackingId": payment.order_tracking_id,
                                           "orderMerchantReference": payment.tx_ref, "status": 200})
        self.assertFalse(CourseApproval.objects.exists())
        self.pp.pay(payment)
        self.client.get(reverse("payments:pesapal_ipn"), params)
        self.assertTrue(CourseApproval.objects.filter(student=self.student, is_placement_test_paid=True).exists())
        # Mismatched tracking id is ignored
        self.assertEqual(self.client.get(reverse("payments:pesapal_ipn"), {**params, "OrderTrackingId": "X"}).status_code, 200)

    def test_monthly_fee(self):
        course = Course.objects.create(title="Coding", description="d", charge_registration_fee=False,
                                       placement_test_price=0, charge_monthly_fee=True, has_levels=False,
                                       flat_monthly_price=Decimal("8000"), has_placement_test=False)
        subscription = create_subscription_after_placement_test(self.student, course, "beginner")
        self.client.post(reverse("payments:pay_monthly", args=[subscription.id]))
        payment = OnlinePayment.objects.get()
        self.pp.pay(payment)
        self.come_back(payment)
        monthly = payment.monthly_payment
        monthly.refresh_from_db()
        subscription.refresh_from_db()
        self.assertEqual(monthly.status, "verified")
        self.assertIn("Pesapal", monthly.payment_method)
        self.assertTrue(subscription.has_access())

    @override_settings(PESAPAL_CONSUMER_KEY="wrong")
    def test_bad_keys_show_a_friendly_error(self):
        response = self.client.post(reverse("payments:pay_course", args=[self.course.id]))
        self.assertRedirects(response, reverse("course_detail", args=[self.course.slug]),
                             fetch_redirect_response=False)
        self.assertEqual(OnlinePayment.objects.get().status, OnlinePayment.FAILED)

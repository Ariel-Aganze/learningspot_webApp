"""Online payments with Flutterwave (the Flutterwave API is faked; nothing leaves the machine)."""
import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import CourseApproval, PaymentProof, User
from courses.models import Course, CourseAccess
from subscriptions.utils import create_subscription_after_placement_test

from .models import OnlinePayment

KEYS = dict(FLUTTERWAVE_SECRET_KEY="FLWSECK_TEST-abc", FLUTTERWAVE_WEBHOOK_HASH="hook-secret",
            PAYMENT_CURRENCY="RWF")


class FakeFlutterwave:
    """Stands in for requests.request against api.flutterwave.com."""

    def __init__(self):
        self.created = []          # payloads sent to POST /payments
        self.transactions = {}     # tx_ref -> data returned by verify_by_reference
        self.fail_create = False

    def pay(self, payment, status="successful", amount=None, currency="RWF", payment_type="mobilemoneyrw"):
        self.transactions[payment.tx_ref] = {
            "id": 98765, "tx_ref": payment.tx_ref, "flw_ref": "FLW-REF-1", "status": status,
            "amount": float(payment.amount if amount is None else amount), "charged_amount": float(payment.amount),
            "currency": currency, "payment_type": payment_type,
        }

    def __call__(self, method, url, headers=None, json=None, params=None, timeout=None):
        assert headers["Authorization"] == "Bearer FLWSECK_TEST-abc"
        if method == "POST" and url.endswith("/v3/payments"):
            if self.fail_create:
                return Response(400, {"status": "error", "message": "Invalid"})
            self.created.append(json)
            return Response(200, {"status": "success", "message": "Hosted Link",
                                  "data": {"link": "https://checkout.flutterwave.com/v3/hosted/pay/flwlnk-test"}})
        if method == "GET" and url.endswith("/v3/transactions/verify_by_reference"):
            data = self.transactions.get(params["tx_ref"])
            if data is None:
                return Response(400, {"status": "error", "message": "No transaction was found", "data": None})
            return Response(200, {"status": "success", "message": "Transaction fetched successfully", "data": data})
        raise AssertionError(f"Unexpected call {method} {url}")


class Response:
    def __init__(self, status_code, body):
        self.status_code, self._body = status_code, body

    def json(self):
        return self._body


@override_settings(**KEYS)
class OnlinePaymentTests(TestCase):
    def setUp(self):
        self.fw = FakeFlutterwave()
        patcher = mock.patch("payments.flutterwave.requests.request", self.fw)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.student = User.objects.create_user("stu", email="stu@example.com", password="pw",
                                                user_type="student", first_name="Stu", last_name="Dent")
        self.course = Course.objects.create(title="English", description="d", charge_registration_fee=True,
                                            placement_test_price=Decimal("5000"), has_placement_test=False,
                                            charge_monthly_fee=False)
        self.client.force_login(self.student)

    def start_course_payment(self, course=None):
        course = course or self.course
        response = self.client.post(reverse("payments:pay_course", args=[course.id]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "https://checkout.flutterwave.com/v3/hosted/pay/flwlnk-test")
        return OnlinePayment.objects.latest("id")

    def come_back(self, payment, status="successful"):
        return self.client.get(reverse("payments:callback"),
                               {"status": status, "tx_ref": payment.tx_ref, "transaction_id": "98765"})

    # --- the enrollment page ---

    def test_enrollment_page_offers_online_payment_instead_of_upload(self):
        response = self.client.get(reverse("course_enroll", args=[self.course.id]))
        self.assertContains(response, reverse("payments:pay_course", args=[self.course.id]))
        self.assertContains(response, "Pay RWF 5000")
        self.assertNotContains(response, 'type="file"')
        # A screenshot can't be submitted any more
        self.client.post(reverse("course_enroll", args=[self.course.id]), {})
        self.assertFalse(PaymentProof.objects.exists())

    @override_settings(FLUTTERWAVE_SECRET_KEY="")
    def test_without_keys_the_upload_flow_stays(self):
        response = self.client.get(reverse("course_enroll", args=[self.course.id]))
        self.assertContains(response, 'type="file"')
        self.assertNotContains(response, reverse("payments:pay_course", args=[self.course.id]))

    # --- paying ---

    def test_checkout_is_created_with_the_course_price(self):
        payment = self.start_course_payment()
        sent = self.fw.created[0]
        self.assertEqual(sent["tx_ref"], payment.tx_ref)
        self.assertEqual(sent["amount"], 5000)
        self.assertEqual(sent["currency"], "RWF")
        self.assertEqual(sent["customer"]["email"], "stu@example.com")
        self.assertTrue(sent["redirect_url"].endswith(reverse("payments:callback")))
        self.assertEqual(payment.purpose, OnlinePayment.REGISTRATION)
        self.assertEqual(payment.status, OnlinePayment.PENDING)

    def test_successful_payment_gives_access_once(self):
        payment = self.start_course_payment()
        self.fw.pay(payment)
        response = self.come_back(payment)
        self.assertEqual(response.status_code, 302)
        payment.refresh_from_db()
        self.assertEqual(payment.status, OnlinePayment.SUCCESSFUL)
        self.assertIsNotNone(payment.fulfilled_at)
        self.assertEqual(payment.payment_type, "mobilemoneyrw")
        self.assertTrue(CourseApproval.objects.get(student=self.student, course=self.course).is_placement_test_paid)
        self.assertEqual(PaymentProof.objects.filter(user=self.student, status="approved").count(), 1)
        # Coming back again, or the webhook arriving later, changes nothing.
        self.come_back(payment)
        self.client.post(reverse("payments:webhook"), json.dumps({"event": "charge.completed",
                         "data": {"tx_ref": payment.tx_ref}}), content_type="application/json",
                         HTTP_VERIF_HASH="hook-secret")
        self.assertEqual(PaymentProof.objects.filter(user=self.student).count(), 1)
        # Nothing left to pay
        self.client.post(reverse("payments:pay_course", args=[self.course.id]))
        self.assertEqual(OnlinePayment.objects.count(), 1)

    def test_redirect_saying_successful_is_not_trusted(self):
        payment = self.start_course_payment()
        self.fw.pay(payment, status="pending")
        response = self.come_back(payment, status="successful")
        self.assertRedirects(response, reverse("payments:status", args=[payment.tx_ref]),
                             fetch_redirect_response=False)
        self.assertFalse(CourseApproval.objects.filter(student=self.student).exists())
        # Later Flutterwave confirms it: the waiting page grants access.
        self.fw.pay(payment)
        self.client.get(reverse("payments:status", args=[payment.tx_ref]))
        self.assertTrue(CourseApproval.objects.filter(student=self.student, is_placement_test_paid=True).exists())

    def test_underpayment_or_wrong_currency_gives_no_access(self):
        payment = self.start_course_payment()
        self.fw.pay(payment, amount=500)
        self.come_back(payment)
        payment.refresh_from_db()
        self.assertIsNone(payment.fulfilled_at)
        self.assertIn("Paid 500", payment.failure_reason)
        self.fw.pay(payment, currency="USD")
        self.come_back(payment)
        self.assertFalse(CourseApproval.objects.filter(student=self.student).exists())

    def test_cancelled_payment(self):
        payment = self.start_course_payment()
        self.fw.pay(payment, status="cancelled")
        response = self.come_back(payment, status="cancelled")
        self.assertRedirects(response, reverse("course_detail", args=[self.course.slug]),
                             fetch_redirect_response=False)
        payment.refresh_from_db()
        self.assertEqual(payment.status, OnlinePayment.CANCELLED)

    def test_checkout_error_is_shown(self):
        self.fw.fail_create = True
        response = self.client.post(reverse("payments:pay_course", args=[self.course.id]))
        self.assertRedirects(response, reverse("course_detail", args=[self.course.slug]),
                             fetch_redirect_response=False)
        self.assertEqual(OnlinePayment.objects.get().status, OnlinePayment.FAILED)

    def test_student_needs_an_email(self):
        self.student.email = ""
        self.student.save()
        self.client.post(reverse("payments:pay_course", args=[self.course.id]))
        self.assertEqual(self.fw.created, [])

    def test_someone_elses_reference_is_refused(self):
        payment = self.start_course_payment()
        self.fw.pay(payment)
        other = User.objects.create_user("other", email="o@example.com", password="pw", user_type="student")
        self.client.force_login(other)
        self.come_back(payment)
        payment.refresh_from_db()
        self.assertIsNone(payment.fulfilled_at)

    # --- webhook ---

    def test_webhook_checks_the_secret_and_reverifies(self):
        payment = self.start_course_payment()
        self.fw.pay(payment)
        self.client.logout()
        url = reverse("payments:webhook")
        body = json.dumps({"event": "charge.completed", "data": {"tx_ref": payment.tx_ref, "status": "successful"}})
        self.assertEqual(self.client.post(url, body, content_type="application/json").status_code, 401)
        self.assertEqual(self.client.post(url, body, content_type="application/json",
                                          HTTP_VERIF_HASH="wrong").status_code, 401)
        self.assertFalse(CourseApproval.objects.exists())
        self.assertEqual(self.client.post(url, body, content_type="application/json",
                                          HTTP_VERIF_HASH="hook-secret").status_code, 200)
        self.assertTrue(CourseApproval.objects.filter(student=self.student, is_placement_test_paid=True).exists())
        unknown = json.dumps({"event": "charge.completed", "data": {"tx_ref": "LS-NOPE"}})
        self.assertEqual(self.client.post(url, unknown, content_type="application/json",
                                          HTTP_VERIF_HASH="hook-secret").status_code, 200)

    def test_webhook_payload_alone_never_grants_access(self):
        payment = self.start_course_payment()   # Flutterwave knows nothing about a payment
        self.client.post(reverse("payments:webhook"),
                         json.dumps({"event": "charge.completed", "data": {"tx_ref": payment.tx_ref,
                                     "status": "successful", "amount": 5000, "currency": "RWF"}}),
                         content_type="application/json", HTTP_VERIF_HASH="hook-secret")
        self.assertFalse(CourseApproval.objects.exists())

    # --- self-paced renewal and monthly fees ---

    def test_self_paced_renewal(self):
        course = Course.objects.create(title="Business English", description="d", is_self_paced=True,
                                       charge_registration_fee=True, placement_test_price=Decimal("20000"),
                                       charge_monthly_fee=False, access_days=30)
        first = self.start_course_payment(course)
        self.fw.pay(first)
        self.come_back(first)
        self.assertEqual(CourseAccess.objects.filter(student=self.student, course=course).count(), 1)
        CourseAccess.objects.filter(student=self.student).update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertContains(self.client.get(reverse("course_enroll", args=[course.id])), "Renew your access")
        renewal = self.start_course_payment(course)
        self.assertEqual(renewal.purpose, OnlinePayment.RENEWAL)
        self.fw.pay(renewal)
        self.come_back(renewal)
        access = CourseAccess.objects.filter(student=self.student, course=course).order_by("-started_at").first()
        self.assertFalse(access.is_expired)
        self.assertEqual(CourseAccess.objects.filter(student=self.student, course=course).count(), 2)

    def test_monthly_fee(self):
        course = Course.objects.create(title="Coding", description="d", charge_registration_fee=False,
                                       placement_test_price=0, charge_monthly_fee=True, has_levels=False,
                                       flat_monthly_price=Decimal("8000"), has_placement_test=False)
        subscription = create_subscription_after_placement_test(self.student, course, "beginner")
        self.assertContains(self.client.get(reverse("subscriptions:make_payment", args=[subscription.id])),
                            reverse("payments:pay_monthly", args=[subscription.id]))
        response = self.client.post(reverse("payments:pay_monthly", args=[subscription.id]))
        self.assertEqual(response.status_code, 302)
        payment = OnlinePayment.objects.get()
        self.assertEqual(payment.amount, Decimal("8000"))
        self.assertEqual(payment.purpose, OnlinePayment.MONTHLY)
        self.fw.pay(payment)
        response = self.come_back(payment)
        self.assertRedirects(response, reverse("subscriptions:detail", args=[subscription.id]),
                             fetch_redirect_response=False)
        monthly = payment.monthly_payment
        monthly.refresh_from_db()
        subscription.refresh_from_db()
        self.assertEqual(monthly.status, "verified")
        self.assertEqual(monthly.amount_paid, Decimal("8000"))
        self.assertIn("Flutterwave", monthly.payment_method)
        self.assertTrue(subscription.has_access())

    # --- admin ---

    def test_admin_page(self):
        payment = self.start_course_payment()
        admin = User.objects.create_user("boss", password="pw", user_type="admin", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        response = self.client.get(reverse("payments:admin_list"))
        self.assertContains(response, payment.tx_ref)
        self.fw.pay(payment)
        self.client.post(reverse("payments:admin_recheck", args=[payment.id]))
        payment.refresh_from_db()
        self.assertIsNotNone(payment.fulfilled_at)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("payments:admin_list")).status_code, 302)

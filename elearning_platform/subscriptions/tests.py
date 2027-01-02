from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from courses.forms import CourseForm
from courses.models import Course, CourseLevel
from subscriptions.models import SubscriptionSettings, get_effective_subscription_settings
from subscriptions.utils import create_subscription_after_placement_test


def make_course(**kw):
    defaults = dict(title="English", slug="english", description="d", placement_test_price=0, charge_registration_fee=False)
    defaults.update(kw)
    return Course.objects.create(**defaults)


class NoLevelProgramPricingTests(TestCase):
    def setUp(self):
        self.flat = make_course(title="Coding", slug="coding", has_levels=False,
                                flat_monthly_price=Decimal("8000"))
        self.leveled = make_course()
        CourseLevel.objects.create(course=self.leveled, level="beginner", description="b", price=5000)
        CourseLevel.objects.create(course=self.leveled, level="advanced", description="a", price=10000)

    def test_same_price_for_every_level(self):
        for level in ["beginner", "intermediate", "advanced", None]:
            self.assertEqual(self.flat.get_level_price(level), Decimal("8000"))

    def test_leveled_course_unchanged(self):
        self.assertEqual(self.leveled.get_level_price("beginner"), 5000)
        self.assertEqual(self.leveled.get_level_price("advanced"), 10000)
        self.assertIsNone(self.leveled.get_level_price("intermediate"))

    def test_subscription_settings_use_flat_price(self):
        for course_specific in (True, False):
            gs = SubscriptionSettings.get_settings()
            gs.enable_course_specific_settings = course_specific
            gs.save()
            settings = get_effective_subscription_settings(self.flat)
            self.assertEqual(settings.get_price_for_level("advanced"), Decimal("8000"))

    def test_new_subscription_and_level_change_keep_flat_price(self):
        student = User.objects.create_user("stu", password="pw")
        sub = create_subscription_after_placement_test(student, self.flat, "beginner")
        self.assertEqual(sub.monthly_price, Decimal("8000"))
        self.assertTrue(sub.update_level_and_price("advanced"))
        sub.refresh_from_db()
        self.assertEqual(sub.proficiency_level, "advanced")
        self.assertEqual(sub.monthly_price, Decimal("8000"))

    def test_level_change_on_leveled_course_uses_course_price(self):
        # Regression: update_level_and_price called a method that does not
        # exist on the global settings and always crashed.
        student = User.objects.create_user("stu2", password="pw")
        sub = create_subscription_after_placement_test(student, self.leveled, "beginner")
        settings = get_effective_subscription_settings(self.leveled)
        sub.update_level_and_price("advanced")
        sub.refresh_from_db()
        self.assertEqual(sub.monthly_price, settings.get_price_for_level("advanced"))

    def test_no_levels_requires_price(self):
        with self.assertRaises(ValidationError):
            make_course(title="Music", slug="music", has_levels=False)

    def test_course_form_requires_price_without_levels(self):
        form = CourseForm(data={
            "title": "Music", "description": "A long enough description of music",
            "placement_test_price": "0", "charge_monthly_fee": "on",
            "has_levels": "", "flat_monthly_price": "",
            "is_active": "on",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("flat_monthly_price", form.errors)

    def test_course_page_shows_single_fee(self):
        student = User.objects.create_user("viewer", password="pw")
        self.client.force_login(student)
        html = self.client.get(reverse("course_detail", args=[self.flat.slug])).content.decode()
        self.assertIn("One price for all students", html)
        self.assertIn("RWF 8000", html)
        self.assertNotIn("Course Levels:", html)


class ReceiptPdfTests(TestCase):
    """The receipt PDF (reportlab, QR code) still renders after library upgrades."""

    def test_student_downloads_a_receipt_for_a_verified_payment(self):
        from django.utils import timezone

        from subscriptions.utils import create_monthly_payment

        student = User.objects.create_user("payer", password="pw", user_type="student",
                                           first_name="Pay", last_name="Er")
        course = make_course(title="Coding", slug="coding", has_levels=False, charge_monthly_fee=True,
                             flat_monthly_price=Decimal("8000"))
        subscription = create_subscription_after_placement_test(student, course, "beginner")
        payment = create_monthly_payment(subscription, timezone.now().date().replace(day=1))
        payment.amount_paid = Decimal("8000")
        payment.payment_reference = "REF123"
        payment.save()
        payment.verify_payment(None, "test")
        self.client.force_login(student)
        response = self.client.get(reverse("subscriptions:download_receipt", args=[payment.id]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        content = b"".join(response.streaming_content) if response.streaming else response.content
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertGreater(len(content), 1500)

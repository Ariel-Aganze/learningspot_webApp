"""End-to-end enrollment for every way a course can be set up."""
import tempfile
from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import PaymentProof, User
from courses.forms import CourseForm
from courses.models import Course
from quizzes.models import Quiz, QuizAttempt
from subscriptions.models import MonthlySubscription
from subscriptions.utils import check_overdue_subscriptions, send_payment_reminder


def png():
    buf = BytesIO()
    Image.new("RGB", (2, 2)).save(buf, format="PNG")
    return SimpleUploadedFile("proof.png", buf.getvalue(), content_type="image/png")


@override_settings(ADMINS=[], SITE_URL="https://ls.example")
class EnrollmentFlowTests(TestCase):
    def setUp(self):
        self.override = override_settings(MEDIA_ROOT=tempfile.mkdtemp())
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.admin = User.objects.create_user(
            "boss", email="boss@example.com", password="pw",
            user_type="admin", is_staff=True, is_superuser=True,
        )
        self.student = User.objects.create_user("stu", email="stu@example.com", password="pw")
        self.client.force_login(self.student)

    def course(self, **setup):
        n = Course.objects.count() + 1
        defaults = dict(title=f"Course {n}", slug=f"course-{n}", description="d",
                        charge_registration_fee=False, placement_test_price=0,
                        has_placement_test=False, charge_monthly_fee=False, has_levels=False)
        defaults.update(setup)
        return Course.objects.create(**defaults)

    def enroll(self, course, **data):
        return self.client.post(reverse("course_enroll", args=[course.id]), data)

    def approve(self, course):
        proof = PaymentProof.objects.get(user=self.student, course=course)
        self.client.force_login(self.admin)
        self.client.post(reverse("payment_approval", args=[proof.id]), {"action": "approve"})
        self.client.force_login(self.student)

    def subscription(self, course):
        return MonthlySubscription.objects.filter(student=self.student, course=course).first()

    # --- Completely free ---
    def test_free_course_one_click_and_immediate_access(self):
        course = self.course()
        self.assertTrue(course.is_free)
        mail.outbox.clear()
        response = self.enroll(course)
        self.assertRedirects(response, reverse("student_course_dashboard", args=[course.slug]),
                             fetch_redirect_response=False)
        sub = self.subscription(course)
        self.assertEqual(sub.status, "active")
        self.assertEqual(sub.monthly_price, 0)
        self.assertEqual(self.client.get(reverse("student_course_dashboard", args=[course.slug])).status_code, 200)
        self.assertTrue(any("boss@example.com" in m.to for m in mail.outbox))

    def test_free_enrollment_requires_post(self):
        course = self.course()
        self.client.get(reverse("course_enroll", args=[course.id]))
        self.assertFalse(PaymentProof.objects.filter(course=course).exists())

    def test_enrolling_twice_notifies_once(self):
        course = self.course()
        self.enroll(course)
        mail.outbox.clear()
        self.enroll(course)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(PaymentProof.objects.filter(course=course).count(), 1)

    # --- No registration fee, placement test, flat monthly fee ---
    def test_free_registration_then_placement_test(self):
        course = self.course(has_placement_test=True, charge_monthly_fee=True,
                             flat_monthly_price=Decimal("7000"))
        Quiz.objects.create(title="Placement", course=course, is_placement_test=True)
        response = self.enroll(course)
        self.assertRedirects(response, reverse("take_placement_test", args=[course.id]),
                             fetch_redirect_response=False)
        self.assertIsNone(self.subscription(course))  # created from the test result
        response = self.client.get(reverse("take_placement_test", args=[course.id]))
        self.assertTrue(QuizAttempt.objects.filter(student=self.student).exists())

    # --- Registration fee, no placement test, monthly fee ---
    def test_paid_registration_then_monthly_fee(self):
        course = self.course(charge_registration_fee=True, placement_test_price=Decimal("10000"),
                             charge_monthly_fee=True, flat_monthly_price=Decimal("5000"))
        self.enroll(course, proof_image=png())
        self.assertEqual(PaymentProof.objects.get(course=course).status, "pending")
        self.assertIsNone(self.subscription(course))
        self.approve(course)
        sub = self.subscription(course)
        self.assertEqual(sub.status, "pending_payment")
        self.assertEqual(sub.monthly_price, Decimal("5000"))
        self.assertFalse(sub.has_access())

    def test_paid_registration_requires_proof(self):
        course = self.course(charge_registration_fee=True, placement_test_price=Decimal("10000"))
        self.enroll(course)
        self.assertFalse(PaymentProof.objects.filter(course=course).exists())

    # --- Registration fee only (course itself free) ---
    def test_registration_fee_only_gives_access_after_approval(self):
        course = self.course(charge_registration_fee=True, placement_test_price=Decimal("3000"))
        self.enroll(course, proof_image=png())
        self.approve(course)
        sub = self.subscription(course)
        self.assertEqual(sub.status, "active")
        self.assertTrue(sub.has_access())
        self.assertEqual(self.client.get(reverse("student_course_dashboard", args=[course.slug])).status_code, 200)

    # --- Placement test gate ---
    def test_cannot_take_placement_test_without_registering(self):
        course = self.course(charge_registration_fee=True, placement_test_price=Decimal("3000"),
                             has_placement_test=True)
        Quiz.objects.create(title="Placement", course=course, is_placement_test=True)
        self.client.get(reverse("take_placement_test", args=[course.id]))
        self.assertFalse(QuizAttempt.objects.exists())

    def test_placement_test_disabled_for_course(self):
        course = self.course()
        Quiz.objects.create(title="Placement", course=course, is_placement_test=True)
        self.enroll(course)
        self.client.get(reverse("take_placement_test", args=[course.id]))
        self.assertFalse(QuizAttempt.objects.exists())

    # --- Billing jobs leave free courses alone ---
    def test_free_course_never_overdue_or_reminded(self):
        course = self.course()
        self.enroll(course)
        sub = self.subscription(course)
        sub.status = "pending_payment"
        sub.next_billing_date = timezone.now().date() - timedelta(days=3)
        sub.save()
        check_overdue_subscriptions()
        sub.refresh_from_db()
        self.assertEqual(sub.status, "pending_payment")
        self.assertTrue(sub.has_access())
        self.assertFalse(send_payment_reminder(sub, "overdue"))


class CourseSetupFormTests(TestCase):
    base = {"title": "Music Basics", "description": "A long enough description",
            "overview": "", "placement_test_price": "", "flat_monthly_price": "", "is_active": "on"}

    def form(self, **switches):
        data = dict(self.base)
        data.update({k: "on" for k, v in switches.items() if v})
        if "fee" in switches:
            data["placement_test_price"] = switches.pop("fee")
            data.pop("fee", None)
        return CourseForm(data=data)

    def test_everything_off_is_a_valid_free_course(self):
        form = self.form()
        self.assertTrue(form.is_valid(), form.errors)
        course = form.save()
        self.assertTrue(course.is_free)

    def test_registration_fee_needs_an_amount(self):
        form = self.form(charge_registration_fee=True)
        self.assertIn("placement_test_price", form.errors)

    def test_registration_fee_with_amount_is_valid(self):
        form = self.form(charge_registration_fee=True, fee="10000")
        self.assertTrue(form.is_valid(), form.errors)

    def test_monthly_fee_without_levels_needs_price(self):
        form = self.form(charge_monthly_fee=True)
        self.assertIn("flat_monthly_price", form.errors)

    def test_monthly_fee_with_levels_valid(self):
        form = self.form(charge_monthly_fee=True, has_levels=True)
        self.assertTrue(form.is_valid(), form.errors)


@override_settings(ADMINS=[], SITE_URL="https://ls.example")
class OrganizationProgramTests(TestCase):
    def setUp(self):
        from accounts.models import Organization
        self.Organization = Organization
        self.admin = User.objects.create_user(
            "boss", email="boss@example.com", password="pw",
            user_type="admin", is_staff=True, is_superuser=True,
        )
        self.program = Course.objects.create(
            title="Workplace English", slug="workplace-english", description="d",
            is_organization_program=True, price_per_employee=Decimal("40000"),
            charge_registration_fee=True, placement_test_price=Decimal("5000"),  # ignored
        )
        self.regular = Course.objects.create(
            title="English", slug="english", description="d", charge_registration_fee=False,
            charge_monthly_fee=False, has_placement_test=False,
        )

    def request_data(self, **over):
        import time

        from django.core import signing

        from elearning_platform.human_check import CHECKBOX, SALT, TOKEN
        data = {"organization_name": "Acme Ltd", "contact_person": "Jane Doe",
                "contact_email": "jane@acme.example", "contact_phone": "0788000000",
                "number_of_employees": "12", "preferred_start_date": "", "message": "", "website": "",
                CHECKBOX: "on", TOKEN: signing.dumps(time.time() - 10, salt=SALT)}
        data.update(over)
        return data

    def test_request_needs_not_a_robot_check(self):
        from accounts.models import OrganizationEnrollment
        from elearning_platform.human_check import CHECKBOX, TOKEN
        data = self.request_data()
        del data[CHECKBOX], data[TOKEN]
        response = self.client.post(reverse("organization_program_enroll", args=[self.program.id]), data)
        self.assertContains(response, "not a robot")
        self.assertContains(response, "Acme Ltd")  # what they typed is kept
        self.assertFalse(OrganizationEnrollment.objects.exists())

    def test_request_too_fast_rejected(self):
        import time

        from django.core import signing

        from accounts.models import OrganizationEnrollment
        from elearning_platform.human_check import SALT, TOKEN
        self.client.post(reverse("organization_program_enroll", args=[self.program.id]),
                         self.request_data(**{TOKEN: signing.dumps(time.time(), salt=SALT)}))
        self.assertFalse(OrganizationEnrollment.objects.exists())

    def test_request_form_shows_checkbox(self):
        response = self.client.get(reverse("organization_program_enroll", args=[self.program.id]))
        self.assertContains(response, 'name="not_a_robot"')

    def test_program_never_charges_individual_fees(self):
        self.program.refresh_from_db()
        self.assertFalse(self.program.charge_registration_fee)
        self.assertFalse(self.program.charge_monthly_fee)
        self.assertFalse(self.program.has_placement_test)
        self.assertFalse(self.program.is_free)

    def test_program_requires_price_per_employee(self):
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            Course.objects.create(title="Leadership", slug="leadership", description="d",
                                  is_organization_program=True)

    def test_public_pages_list_programs_separately(self):
        html = self.client.get(reverse("organization_programs")).content.decode()
        self.assertIn("Workplace English", html)
        self.assertIn("RWF 40000", html)
        catalog = self.client.get(reverse("course_list")).content.decode()
        self.assertNotIn("Workplace English", catalog)
        self.assertIn("programs for organizations", catalog)

    def test_organization_request_creates_pending_enrollment_and_notifies(self):
        from accounts.models import OrganizationEnrollment
        mail.outbox.clear()
        response = self.client.post(reverse("organization_program_enroll", args=[self.program.id]),
                                    self.request_data())
        self.assertContains(response, "Request received")
        e = OrganizationEnrollment.objects.get()
        self.assertEqual(e.status, "pending")
        self.assertEqual(e.number_of_employees, 12)
        self.assertEqual(e.price_per_employee, Decimal("40000"))
        self.assertEqual(e.total_price, Decimal("480000"))
        self.assertIsNone(e.organization)
        admin_mail = [m for m in mail.outbox if "boss@example.com" in m.to]
        self.assertEqual(len(admin_mail), 1)
        self.assertIn("Acme Ltd", admin_mail[0].subject)

    def test_request_needs_at_least_one_employee(self):
        from accounts.models import OrganizationEnrollment
        self.client.post(reverse("organization_program_enroll", args=[self.program.id]),
                         self.request_data(number_of_employees="0"))
        self.assertFalse(OrganizationEnrollment.objects.exists())

    def test_honeypot_blocks_bots(self):
        from accounts.models import OrganizationEnrollment
        self.client.post(reverse("organization_program_enroll", args=[self.program.id]),
                         self.request_data(website="http://spam.example"))
        self.assertFalse(OrganizationEnrollment.objects.exists())

    def test_request_form_only_for_organization_programs(self):
        response = self.client.get(reverse("organization_program_enroll", args=[self.regular.id]))
        self.assertEqual(response.status_code, 404)

    def test_individual_cannot_enroll_in_program(self):
        student = User.objects.create_user("stu", password="pw")
        self.client.force_login(student)
        response = self.client.post(reverse("course_enroll", args=[self.program.id]))
        self.assertRedirects(response, reverse("organization_program_enroll", args=[self.program.id]),
                             fetch_redirect_response=False)
        self.assertFalse(PaymentProof.objects.filter(course=self.program).exists())

    def test_admin_approval_creates_new_organization(self):
        from accounts.models import OrganizationEnrollment
        self.client.post(reverse("organization_program_enroll", args=[self.program.id]), self.request_data())
        e = OrganizationEnrollment.objects.get()
        self.client.force_login(self.admin)
        response = self.client.post(reverse("review_organization_enrollment", args=[e.id]), {"action": "approve"})
        e.refresh_from_db()
        self.assertEqual(e.status, "approved")
        org = e.organization
        self.assertEqual(org.name, "Acme Ltd")
        self.assertEqual(org.contact_email, "jane@acme.example")
        # No training period yet: admin is sent to set it.
        self.assertRedirects(response, reverse("set_organization_period", args=[org.id]),
                             fetch_redirect_response=False)

    def test_admin_approval_links_existing_organization(self):
        from accounts.models import OrganizationEnrollment
        org = self.Organization.objects.create(
            name="Acme Ltd", contact_person="J", contact_email="j@acme.example",
            start_date=timezone.now().date(), end_date=timezone.now().date() + timedelta(days=90))
        self.client.post(reverse("organization_program_enroll", args=[self.program.id]),
                         self.request_data(organization_name="acme ltd"))
        e = OrganizationEnrollment.objects.get()
        self.client.force_login(self.admin)
        response = self.client.post(reverse("review_organization_enrollment", args=[e.id]), {"action": "approve"})
        e.refresh_from_db()
        self.assertEqual(e.organization, org)
        self.assertEqual(self.Organization.objects.count(), 1)
        self.assertRedirects(response, reverse("organization_detail", args=[org.id]) + "#programs",
                             fetch_redirect_response=False)

    def test_admin_reject(self):
        from accounts.models import OrganizationEnrollment
        self.client.post(reverse("organization_program_enroll", args=[self.program.id]), self.request_data())
        e = OrganizationEnrollment.objects.get()
        self.client.force_login(self.admin)
        self.client.post(reverse("review_organization_enrollment", args=[e.id]), {"action": "reject"})
        e.refresh_from_db()
        self.assertEqual(e.status, "rejected")
        self.assertIsNone(e.organization)

    def test_non_admin_cannot_review(self):
        from accounts.models import OrganizationEnrollment
        self.client.post(reverse("organization_program_enroll", args=[self.program.id]), self.request_data())
        e = OrganizationEnrollment.objects.get()
        self.client.force_login(User.objects.create_user("stu", password="pw"))
        self.client.post(reverse("review_organization_enrollment", args=[e.id]), {"action": "approve"})
        e.refresh_from_db()
        self.assertEqual(e.status, "pending")

    def test_admin_adds_enrollment_and_sees_seats(self):
        from accounts.models import OrganizationEnrollment, StudentCourseAssignment
        org = self.Organization.objects.create(name="Beta", contact_person="B", contact_email="b@beta.example")
        self.client.force_login(self.admin)
        self.client.post(reverse("add_organization_enrollment", args=[org.id]),
                         {"course": self.program.id, "number_of_employees": "2", "price_per_employee": ""})
        e = OrganizationEnrollment.objects.get(organization=org)
        self.assertEqual(e.status, "approved")
        self.assertEqual(e.price_per_employee, Decimal("40000"))
        self.assertEqual(e.total_price, Decimal("80000"))
        for i in range(3):
            emp = User.objects.create_user(f"emp{i}", password="pw")
            StudentCourseAssignment.objects.create(student=emp, course=self.program,
                                                   organization=org, assigned_by=self.admin)
        self.assertEqual(e.seats_used, 3)
        html = self.client.get(reverse("organization_detail", args=[org.id])).content.decode()
        self.assertIn("3 / 2", html)
        self.assertIn("Over the number enrolled", html)

    def test_admin_dashboard_and_navbar_show_requests(self):
        self.client.post(reverse("organization_program_enroll", args=[self.program.id]), self.request_data())
        self.client.force_login(self.admin)
        html = self.client.get(reverse("admin_dashboard")).content.decode()
        self.assertIn("Program requests from organizations", html)
        self.assertIn("Acme Ltd", html)
        self.assertIn("Organization requests", html)

    def test_course_form_organization_program(self):
        form = CourseForm(data={
            "title": "Team Leadership", "description": "A long enough description",
            "overview": "", "is_organization_program": "on", "price_per_employee": "",
            "charge_registration_fee": "on", "placement_test_price": "", "is_active": "on",
        })
        self.assertIn("price_per_employee", form.errors)
        form = CourseForm(data={
            "title": "Team Leadership", "description": "A long enough description",
            "overview": "", "is_organization_program": "on", "price_per_employee": "30000",
            "charge_registration_fee": "on", "placement_test_price": "", "is_active": "on",
        })
        self.assertTrue(form.is_valid(), form.errors)
        course = form.save()
        self.assertFalse(course.charge_registration_fee)

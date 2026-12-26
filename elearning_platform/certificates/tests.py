import base64
import io
from datetime import date, timedelta
from unittest import mock

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image, ImageDraw

from accounts.models import CoursePeriod, TeacherAssignment, User
from courses.models import Course, CourseAccess, CourseProgress

from . import services
from .models import Certificate, CertificateProgram, Signature
from .render import CertificateArt, render_jpeg, render_pdf
from .signatures import SignatureError, clean, from_data_url


def signature_png(transparent=False):
    img = Image.new("RGBA" if transparent else "RGB", (600, 200), (0, 0, 0, 0) if transparent else "white")
    d = ImageDraw.Draw(img)
    d.line([(40, 150), (160, 40), (260, 150), (380, 50), (520, 140)], fill="black", width=8)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def fake_jpeg(*args, **kwargs):
    return b"\xff\xd8fake"


class SignatureCleaningTests(TestCase):
    def test_paper_background_becomes_transparent(self):
        out = Image.open(io.BytesIO(clean(signature_png())))
        self.assertEqual(out.mode, "RGBA")
        self.assertEqual(out.getpixel((0, 0))[3], 0)            # corner: paper → transparent
        self.assertLess(out.width, 600)                         # cropped to the ink
        self.assertGreater(max(out.getchannel("A").getdata()), 200)

    def test_blank_image_is_refused(self):
        buf = io.BytesIO()
        Image.new("RGB", (300, 100), "white").save(buf, "PNG")
        with self.assertRaises(SignatureError):
            clean(buf.getvalue())

    def test_not_an_image_is_refused(self):
        with self.assertRaises(SignatureError):
            clean(b"hello")

    def test_drawn_signature(self):
        data_url = "data:image/png;base64," + base64.b64encode(signature_png(transparent=True)).decode()
        out = Image.open(io.BytesIO(from_data_url(data_url)))
        self.assertEqual(out.mode, "RGBA")
        with self.assertRaises(SignatureError):
            from_data_url("data:text/html;base64,AAAA")


class RenderTests(TestCase):
    def test_pdf_and_preview(self):
        art = CertificateArt(student_name="Aline Uwimana", course_title="English Program",
                             completed_on=date(2026, 12, 20), code="LS-AAAA-BBBB", issued_on=date(2026, 12, 26),
                             verify_url="https://example.com/certificates/verify/LS-AAAA-BBBB/",
                             teacher_name="Teacher", teacher_signature=clean(signature_png()),
                             signer_name="Admin", signer_signature=b"broken bytes are ignored")
        self.assertTrue(render_pdf(art).startswith(b"%PDF"))
        art.watermark, art.teacher_name = "PREVIEW", ""
        self.assertTrue(render_jpeg(art, width=600).startswith(b"\xff\xd8"))


class CertificateTestBase(TestCase):
    def setUp(self):
        self.course = Course.objects.create(title="English Program", description="English",
                                            placement_test_price=0, charge_registration_fee=False)
        self.student = User.objects.create_user("aline", email="aline@example.com", password="x",
                                                first_name="Aline", last_name="Uwimana", user_type="student")
        self.other = User.objects.create_user("bob", password="x", user_type="student")
        self.teacher = User.objects.create_user("raissa", password="x", first_name="Raissa",
                                                last_name="Mahirwe", user_type="teacher")
        self.admin = User.objects.create_user("boss", password="x", first_name="Ariel", last_name="Aganze",
                                              user_type="admin", is_staff=True)
        TeacherAssignment.objects.create(student=self.student, course=self.course, teacher=self.teacher)

    def sign(self, user, title=""):
        return Signature.objects.create(user=user, image=clean(signature_png()), title=title)

    def program(self, rule=CertificateProgram.RULE_WORK):
        return CertificateProgram.objects.create(course=self.course, rule=rule)

    def pending(self):
        cert, _ = services.create(self.student, self.course, date(2026, 12, 20))
        return cert


class CompletionTests(CertificateTestBase):
    def test_finishing_a_self_paced_course_prepares_a_certificate(self):
        self.program()
        with self.captureOnCommitCallbacks(execute=True):
            CourseAccess.objects.create(student=self.student, course=self.course, completed_at=timezone.now())
        cert = Certificate.objects.get(student=self.student)
        self.assertEqual(cert.status, Certificate.PENDING)
        self.assertEqual(cert.student_name, "Aline Uwimana")
        self.assertEqual(cert.teacher, self.teacher)
        self.assertRegex(cert.code, r"^LS-[A-Z2-9]{4}-[A-Z2-9]{4}$")

    def test_course_progress_completion(self):
        self.program()
        with self.captureOnCommitCallbacks(execute=True):
            CourseProgress.objects.create(user=self.student, course=self.course, status="completed",
                                          progress_percentage=100, completed_at=timezone.now())
        self.assertEqual(Certificate.objects.filter(student=self.student).count(), 1)

    def test_nothing_without_a_program_or_with_manual_rule(self):
        with self.captureOnCommitCallbacks(execute=True):
            CourseAccess.objects.create(student=self.student, course=self.course, completed_at=timezone.now())
        self.assertFalse(Certificate.objects.exists())
        self.program(CertificateProgram.RULE_MANUAL)
        self.assertEqual(services.scan(), 0)

    def test_scan_handles_period_rule_once_and_respects_dismissals(self):
        self.program(CertificateProgram.RULE_PERIOD)
        today = timezone.localdate()
        CoursePeriod.objects.create(student=self.student, course=self.course,
                                    start_date=today - timedelta(days=60), end_date=today - timedelta(days=1))
        CoursePeriod.objects.create(student=self.other, course=self.course,
                                    start_date=today, end_date=today + timedelta(days=30))
        self.assertEqual(services.scan(), 1)
        self.assertEqual(services.scan(), 0)
        cert = Certificate.objects.get()
        self.assertEqual(cert.completed_on, today - timedelta(days=1))
        services.dismiss(cert, self.admin)
        self.assertEqual(services.scan(), 0)

    def test_teachers_completing_do_not_get_certificates(self):
        self.program()
        with self.captureOnCommitCallbacks(execute=True):
            CourseAccess.objects.create(student=self.teacher, course=self.course, completed_at=timezone.now())
        self.assertFalse(Certificate.objects.exists())


class IssueTests(CertificateTestBase):
    def test_needs_signatures(self):
        cert = self.pending()
        cert.signer = self.admin
        self.assertEqual(len(services.problems(cert)), 2)   # teacher and admin have no signature
        with self.assertRaises(ValueError):
            services.issue(cert, self.admin)

    def test_issue_copies_signatures_and_emails_student(self):
        self.sign(self.teacher, "English teacher")
        admin_sig = self.sign(self.admin, "Director")
        cert = self.pending()
        cert.signer = self.admin
        cert.save()
        services.issue(cert, self.admin)
        cert.refresh_from_db()
        self.assertTrue(cert.is_issued)
        self.assertEqual(cert.teacher_title, "English teacher")
        self.assertEqual(cert.signer_name, "Ariel Aganze")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(cert.code, mail.outbox[0].body)
        # Changing the signature later doesn't change the issued certificate.
        admin_sig.image = b"new"
        admin_sig.save()
        cert.refresh_from_db()
        self.assertNotEqual(bytes(cert.signer_signature), b"new")

    def test_issue_without_teacher(self):
        self.sign(self.admin)
        cert = self.pending()
        cert.teacher, cert.signer = None, self.admin
        cert.save()
        services.issue(cert, self.admin)
        self.assertEqual(Certificate.objects.get().teacher_name, "")

    def test_all_caps_names_are_tidied(self):
        self.student.first_name, self.student.last_name = "Raissa", "MAHIRWE"
        self.student.save()
        self.assertEqual(self.pending().student_name, "Raissa Mahirwe")

    def test_only_one_open_certificate_per_course(self):
        first = self.pending()
        second, created = services.create(self.student, self.course, date(2026, 12, 21))
        self.assertFalse(created)
        self.assertEqual(first.pk, second.pk)


@mock.patch("certificates.views.render_jpeg", fake_jpeg)
class AdminViewTests(CertificateTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.admin)

    def test_pages_load(self):
        cert = self.pending()
        for url in (reverse("certificates:manage"), reverse("certificates:manage") + "?tab=issued",
                    reverse("certificates:programs"), reverse("certificates:create"),
                    reverse("certificates:detail", args=[cert.pk]), reverse("certificates:signature")):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        response = self.client.get(reverse("certificates:preview_image", args=[cert.pk]))
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertIn("no-store", response["Cache-Control"])

    def test_students_and_teachers_are_kept_out(self):
        for user in (self.student, self.teacher):
            self.client.force_login(user)
            self.assertEqual(self.client.get(reverse("certificates:manage")).status_code, 403)
            self.assertEqual(self.client.get(reverse("certificates:programs")).status_code, 403)

    def test_edit_then_issue(self):
        self.sign(self.teacher)
        self.sign(self.admin)
        cert = self.pending()
        response = self.client.post(reverse("certificates:detail", args=[cert.pk]), {
            "student_name": "Aline M. Uwimana", "course_title": "English Program", "level": "Advanced level",
            "completed_on": "2026-12-19", "teacher": self.teacher.pk, "signer": self.admin.pk})
        self.assertEqual(response.status_code, 302)
        self.client.post(reverse("certificates:issue", args=[cert.pk]))
        cert.refresh_from_db()
        self.assertTrue(cert.is_issued)
        self.assertEqual(cert.student_name, "Aline M. Uwimana")
        self.assertEqual(cert.issued_by, self.admin)

    def test_manual_certificate_and_programs(self):
        response = self.client.post(reverse("certificates:create"), {
            "student": self.other.pk, "course": self.course.pk, "completed_on": "2026-12-01"})
        cert = Certificate.objects.get(student=self.other)
        self.assertRedirects(response, reverse("certificates:detail", args=[cert.pk]))
        self.assertEqual(cert.source, "manual")
        response = self.client.post(reverse("certificates:create"), {
            "student": self.other.pk, "course": self.course.pk, "completed_on": "2026-12-01"})
        self.assertContains(response, "already has a certificate")

        self.client.post(reverse("certificates:programs"), {"course": self.course.pk, "rule": "period", "enabled": "on"})
        program = CertificateProgram.objects.get(course=self.course)
        self.assertTrue(program.enabled)
        self.assertEqual(program.rule, "period")
        self.client.post(reverse("certificates:programs"), {"course": self.course.pk, "rule": "period"})
        program.refresh_from_db()
        self.assertFalse(program.enabled)

    def test_revoke(self):
        self.sign(self.admin)
        cert = self.pending()
        cert.teacher, cert.signer = None, self.admin
        cert.save()
        services.issue(cert, self.admin)
        self.client.post(reverse("certificates:revoke", args=[cert.pk]), {"reason": "Issued by mistake"})
        cert.refresh_from_db()
        self.assertTrue(cert.is_revoked)
        self.assertEqual(cert.revoked_reason, "Issued by mistake")


@mock.patch("certificates.views.render_jpeg", fake_jpeg)
class StudentViewTests(CertificateTestBase):
    def issued(self):
        self.sign(self.admin)
        cert = self.pending()
        cert.teacher, cert.signer = None, self.admin
        cert.save()
        return services.issue(cert, self.admin)

    def test_student_sees_own_pending_preview_but_cannot_download(self):
        cert = self.pending()
        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse("certificates:mine")), "Waiting for approval")
        self.assertEqual(self.client.get(reverse("certificates:preview_image", args=[cert.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("certificates:view", args=[cert.pk])).status_code, 200)
        response = self.client.get(reverse("certificates:download", args=[cert.pk]))
        self.assertRedirects(response, reverse("certificates:mine"))

    def test_other_students_cannot_see_it(self):
        cert = self.pending()
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("certificates:preview_image", args=[cert.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("certificates:view", args=[cert.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("certificates:download", args=[cert.pk])).status_code, 404)

    def test_issued_certificate_downloads_as_pdf(self):
        cert = self.issued()
        self.client.force_login(self.student)
        response = self.client.get(reverse("certificates:download", args=[cert.pk]))
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertTrue(response.content.startswith(b"%PDF"))

    def test_student_cannot_upload_a_signature(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("certificates:signature")).status_code, 403)


class SignatureViewTests(CertificateTestBase):
    def test_teacher_uploads_and_removes_signature(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("certificates:signature"), {
            "image": SimpleUploadedFile("sig.png", signature_png(), content_type="image/png"),
            "title": "English teacher"})
        self.assertRedirects(response, reverse("certificates:signature"))
        sig = Signature.objects.get(user=self.teacher)
        self.assertEqual(sig.title, "English teacher")
        self.assertEqual(self.client.get(reverse("certificates:signature_image"))["Content-Type"], "image/png")
        self.client.post(reverse("certificates:signature_delete"))
        self.assertFalse(Signature.objects.filter(user=self.teacher).exists())

    def test_blank_upload_shows_an_error(self):
        self.client.force_login(self.teacher)
        buf = io.BytesIO()
        Image.new("RGB", (300, 100), "white").save(buf, "PNG")
        response = self.client.post(reverse("certificates:signature"), {
            "image": SimpleUploadedFile("sig.png", buf.getvalue(), content_type="image/png")})
        self.assertContains(response, "couldn&#x27;t find a signature")


class VerifyTests(CertificateTestBase):
    def test_verification(self):
        self.sign(self.admin)
        cert = self.pending()
        pending_code = cert.code
        response = self.client.get(reverse("certificates:verify_code", args=[pending_code]))
        self.assertContains(response, "No certificate found")          # not issued yet

        cert.teacher, cert.signer = None, self.admin
        cert.save()
        services.issue(cert, self.admin)
        response = self.client.get(reverse("certificates:verify") + "?code=" + cert.code.lower().replace("-", ""))
        self.assertContains(response, "Valid certificate")
        self.assertContains(response, "Aline Uwimana")
        self.assertNotContains(response, "ls-side")                     # public page, no portal sidebar

        services.revoke(cert, self.admin, "Mistake")
        self.assertContains(self.client.get(reverse("certificates:verify_code", args=[cert.code])),
                            "no longer valid")
        self.assertContains(self.client.get(reverse("certificates:verify") + "?code=LS-ZZZZ-ZZZZ"),
                            "No certificate found")

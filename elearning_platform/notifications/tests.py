import tempfile
from io import BytesIO

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import User
from courses.models import Course
from notifications.admin_notifications import get_admin_emails


def png_upload(name="proof.png"):
    buf = BytesIO()
    Image.new("RGB", (2, 2)).save(buf, format="PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


@override_settings(ADMINS=[("Owner", "owner@example.com")], SITE_URL="https://ls.example")
class AdminRecipientsTests(TestCase):
    def test_includes_settings_admins_and_admin_accounts_deduplicated(self):
        User.objects.create_user("boss", email="boss@example.com", password="x", is_superuser=True)
        User.objects.create_user("adm", email="OWNER@example.com", password="x", user_type="admin")
        User.objects.create_user("noemail", email="", password="x", is_superuser=True)
        User.objects.create_user("gone", email="gone@example.com", password="x",
                                 is_superuser=True, is_active=False)
        User.objects.create_user("stu", email="stu@example.com", password="x")
        self.assertEqual(sorted(e.lower() for e in get_admin_emails()),
                         ["boss@example.com", "owner@example.com"])


@override_settings(ADMINS=[], SITE_URL="https://ls.example")
class EnrollmentNotificationTests(TestCase):
    def setUp(self):
        self.override = override_settings(MEDIA_ROOT=tempfile.mkdtemp())
        self.override.enable()
        self.addCleanup(self.override.disable)
        User.objects.create_user("boss", email="boss@example.com", password="x", is_superuser=True)
        self.student = User.objects.create_user("stu", email="stu@example.com", password="x",
                                                first_name="Ama", last_name="K")
        self.course = Course.objects.create(title="English", slug="english",
                                            description="d", placement_test_price=5000)

    def test_enrolling_emails_admins_once(self):
        self.client.force_login(self.student)
        mail.outbox.clear()
        self.client.post(reverse("course_enroll", args=[self.course.id]),
                         {"proof_image": png_upload()})
        admin_mail = [m for m in mail.outbox if "boss@example.com" in m.to]
        self.assertEqual(len(admin_mail), 1)
        msg = admin_mail[0]
        self.assertIn("New course enrollment", msg.subject)
        self.assertIn("English", msg.subject)
        html = msg.alternatives[0][0]
        self.assertIn("https://ls.example/accounts/dashboard/admin/#pending", html)

"""Uploaded files: Cloudflare R2 storage, access-controlled links, admin Media page.

No test talks to Cloudflare: signed links are computed locally by boto3.
"""
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import PaymentProof, User
from courses.models import Course, CourseModule, Lesson
from elearning_platform import storage as media_storage
from elearning_platform.storage import PrivateMediaStorage, delete_media, list_media, referenced_files, safe_name


def r2():
    return PrivateMediaStorage(
        bucket_name="ls-test", endpoint_url="https://acct123.r2.cloudflarestorage.com",
        access_key="AKIATEST", secret_key="secret", region_name="auto", signature_version="s3v4",
        default_acl=None, querystring_auth=True, querystring_expire=600, file_overwrite=False)


class R2StorageTests(TestCase):
    def test_links_go_through_the_media_view_and_signed_links_expire(self):
        st = r2()
        self.assertEqual(st.url("payment_proofs/my proof.png"), "/media/payment_proofs/my%20proof.png")
        signed = st.signed_url("payment_proofs/x.png")
        self.assertTrue(signed.startswith("https://"))
        self.assertIn("acct123.r2.cloudflarestorage.com", signed)
        self.assertIn("X-Amz-Signature=", signed)
        self.assertIn("X-Amz-Expires=600", signed)

    def test_safe_names(self):
        self.assertEqual(safe_name("lessons/a.pdf"), "lessons/a.pdf")
        for bad in ("", "/etc/passwd", "../manage.py", "lessons/../../x", "a//b", "./a"):
            self.assertIsNone(safe_name(bad), bad)


class CloudMediaViewTests(TestCase):
    def setUp(self):
        self.course = Course.objects.create(title="English", description="d", placement_test_price=0,
                                            charge_registration_fee=False)
        self.owner = User.objects.create_user("own", password="x", user_type="student")
        self.other = User.objects.create_user("oth", password="x", user_type="student")
        PaymentProof.objects.create(user=self.owner, course=self.course, proof_image="payment_proofs/p.png")
        st = r2()
        for target in ("elearning_platform.storage.default_storage", "elearning_platform.media_views.default_storage"):
            patcher = mock.patch(target, st)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_owner_is_redirected_to_a_signed_link(self):
        self.client.force_login(self.owner)
        response = self.client.get("/media/payment_proofs/p.png")
        self.assertEqual(response.status_code, 302)
        self.assertIn("acct123.r2.cloudflarestorage.com", response["Location"])
        self.assertIn("X-Amz-Signature=", response["Location"])
        self.assertEqual(response["Cache-Control"], "private, no-store")

    def test_access_rules_still_apply(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get("/media/payment_proofs/p.png").status_code, 404)
        self.client.logout()
        response = self.client.get("/media/payment_proofs/p.png")
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_public_images_are_open_to_everyone(self):
        response = self.client.get("/media/partners/logos/logo.png")
        self.assertEqual(response.status_code, 302)
        self.assertIn("r2.cloudflarestorage.com", response["Location"])


class MediaHelpersTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.admin = User.objects.create_user("boss", password="x", user_type="admin", is_staff=True)
        course = Course.objects.create(title="Recorded", description="d", is_self_paced=True,
                                       charge_registration_fee=False, charge_monthly_fee=False)
        module = CourseModule.objects.create(course=course, title="M", order=1)
        self.kept = default_storage.save("lessons/kept.pdf", ContentFile(b"%PDF-1"))
        Lesson.objects.create(module=module, title="L", lesson_type="document", file=self.kept, order=1)
        self.orphan = default_storage.save("old/unused.txt", ContentFile(b"bye"))

    def test_list_and_delete_on_disk(self):
        paths = {f["path"]: f for f in list_media()}
        self.assertEqual(set(paths), {self.kept, self.orphan})
        self.assertEqual(paths[self.kept]["type"], "application/pdf")
        self.assertEqual(paths[self.kept]["folder"], "lessons")
        self.assertEqual(delete_media(self.orphan), 3)
        self.assertFalse(Path(self.media, self.orphan).exists())
        self.assertIsNone(delete_media(self.orphan))
        self.assertIsNone(delete_media("../manage.py"))

    def test_every_file_field_counts_as_in_use(self):
        self.assertIn(self.kept, referenced_files())
        self.assertNotIn(self.orphan, referenced_files())

    def test_media_page_and_cleanup_keep_lesson_files(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse("media_management")).content.decode()
        self.assertIn("kept.pdf", html)
        self.assertIn("Stored on the server", html)
        preview = self.client.post(reverse("cleanup_orphaned_files")).json()
        self.assertEqual(preview["orphaned_count"], 1)
        self.assertEqual(preview["preview"], [self.orphan])
        self.client.post(reverse("cleanup_orphaned_files"), {"confirm": "true"})
        self.assertTrue(Path(self.media, self.kept).exists())
        self.assertFalse(Path(self.media, self.orphan).exists())

    def test_delete_view_refuses_paths_outside_media(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("delete_media_file"), {"file_path": "../manage.py"}).json()
        self.assertFalse(response["success"])
        response = self.client.post(reverse("delete_media_file"), {"file_path": self.orphan}).json()
        self.assertTrue(response["success"])

    def test_cloud_storage_flag(self):
        self.assertFalse(media_storage.uses_cloud_storage())
        self.assertTrue(media_storage.uses_cloud_storage(r2()))

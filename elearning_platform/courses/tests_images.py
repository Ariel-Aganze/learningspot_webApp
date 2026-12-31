"""Course images: upload, crop/compress, fallback stock photo, cleanup and public access."""
import io
import shutil
import tempfile
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import User

from .images import prepare_course_image
from .models import COURSE_PHOTOS, Course


def photo(size=(2000, 2000), fmt="PNG", mode="RGB", name="photo.png"):
    buf = io.BytesIO()
    Image.new(mode, size, (200, 60, 60, 128) if mode == "RGBA" else (40, 120, 200)).save(buf, fmt)
    return SimpleUploadedFile(name, buf.getvalue(), content_type=f"image/{fmt.lower()}")


def course_data(**extra):
    data = {"title": "Digital Skills", "description": "Learn computers", "overview": "",
            "charge_registration_fee": "", "placement_test_price": "0", "charge_monthly_fee": "",
            "is_active": "on"}
    data.update(extra)
    return data


class PrepareImageTests(TestCase):
    def test_crops_to_16_10_and_compresses_to_jpeg(self):
        out = prepare_course_image(photo((3000, 3000)), "Digital Skills 101")
        self.assertEqual(out.name, "digital-skills-101.jpg")
        img = Image.open(io.BytesIO(out.read()))
        self.assertEqual(img.format, "JPEG")
        self.assertEqual(img.size, (1600, 1000))

    def test_small_photos_are_not_enlarged_and_transparency_becomes_white(self):
        out = prepare_course_image(photo((800, 400), mode="RGBA"), "x")
        img = Image.open(io.BytesIO(out.read()))
        self.assertEqual(img.size, (640, 400))
        self.assertEqual(img.mode, "RGB")

    def test_rejects_bad_files(self):
        with self.assertRaisesMessage(ValidationError, "isn't an image"):
            prepare_course_image(SimpleUploadedFile("x.png", b"not an image"), "x")
        with self.assertRaisesMessage(ValidationError, "too small"):
            prepare_course_image(photo((300, 200)), "x")
        big = photo((600, 400))
        big.size = 11 * 1024 * 1024
        with self.assertRaisesMessage(ValidationError, "too large"):
            prepare_course_image(big, "x")


class CourseImageTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.admin = User.objects.create_user("boss", password="x", user_type="admin", is_staff=True,
                                              is_superuser=True)
        self.client.force_login(self.admin)

    def test_stock_photo_is_the_same_everywhere_until_an_image_is_uploaded(self):
        course = Course.objects.create(title="French", description="d", placement_test_price=0,
                                       charge_registration_fee=False)
        expected = COURSE_PHOTOS[course.pk % len(COURSE_PHOTOS)]
        self.assertTrue(course.photo_url.endswith(expected))
        for url in (reverse("course_list"), reverse("home"), reverse("course_detail", args=[course.slug])):
            self.assertIn(course.photo_url, self.client.get(url).content.decode(), url)

    def test_admin_creates_a_course_with_an_image(self):
        response = self.client.post(reverse("course_create"), course_data(image=photo()))
        self.assertEqual(response.status_code, 302)
        course = Course.objects.get(title="Digital Skills")
        self.assertTrue(course.image.name.startswith("courses/digital-skills"))
        self.assertEqual(Image.open(Path(self.media, course.image.name)).size, (1600, 1000))
        self.assertEqual(course.photo_url, f"/media/{course.image.name}")
        for url in (reverse("course_list"), reverse("home"), reverse("course_detail", args=[course.slug])):
            self.assertIn(course.photo_url, self.client.get(url).content.decode(), url)

    def test_invalid_image_shows_an_error(self):
        response = self.client.post(reverse("course_create"),
                                    course_data(image=SimpleUploadedFile("x.png", b"nope", content_type="image/png")))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Course.objects.filter(title="Digital Skills").exists())
        self.assertContains(response, "image")

    def test_replacing_or_clearing_deletes_the_old_file(self):
        self.client.post(reverse("course_create"), course_data(image=photo()))
        course = Course.objects.get(title="Digital Skills")
        first = Path(self.media, course.image.name)
        self.assertTrue(first.exists())
        url = reverse("course_update", args=[course.id])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, course_data(image=photo((1200, 900), name="new.png")))
        course.refresh_from_db()
        self.assertFalse(first.exists())
        second = Path(self.media, course.image.name)
        self.assertTrue(second.exists())
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, course_data(**{"image-clear": "on"}))
        course.refresh_from_db()
        self.assertFalse(course.image)
        self.assertFalse(second.exists())

    def test_editing_without_a_new_file_keeps_the_image(self):
        self.client.post(reverse("course_create"), course_data(image=photo()))
        course = Course.objects.get(title="Digital Skills")
        name = course.image.name
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("course_update", args=[course.id]), course_data(description="Changed"))
        course.refresh_from_db()
        self.assertEqual(course.image.name, name)
        self.assertTrue(Path(self.media, name).exists())

    def test_visitors_can_see_course_images(self):
        self.client.post(reverse("course_create"), course_data(image=photo()))
        course = Course.objects.get(title="Digital Skills")
        self.client.logout()
        response = self.client.get(course.photo_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")

import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User

from .models import Partner

def png_bytes():
    from io import BytesIO

    from PIL import Image
    buf = BytesIO()
    Image.new("RGBA", (4, 4), (0, 100, 200, 255)).save(buf, format="PNG")
    return buf.getvalue()


PNG = png_bytes()


class PublicPartnerTests(TestCase):
    def setUp(self):
        self.acme = Partner.objects.create(
            name="Acme Foundation", category="ngo", status="current", start_year=2023,
            description="Supports youth education.", projects="English for 40 staff\n- Teacher workshops",
            website="https://acme.example", logo_url="https://acme.example/logo.png")
        self.old = Partner.objects.create(name="Old Corp", status="past", start_year=2020, end_year=2022)
        self.hidden = Partner.objects.create(name="Secret Partner", is_visible=False)

    def test_home_page_shows_visible_partners(self):
        html = self.client.get(reverse("home")).content.decode()
        self.assertIn('id="partners"', html)
        self.assertIn("Acme Foundation", html)
        self.assertIn("https://acme.example/logo.png", html)
        self.assertIn("Old Corp", html)
        self.assertNotIn("Secret Partner", html)

    def test_home_page_hides_section_when_no_partners(self):
        Partner.objects.all().delete()
        self.assertNotIn('id="partners"', self.client.get(reverse("home")).content.decode())

    def test_partners_page_groups_current_and_past(self):
        html = self.client.get(reverse("partners:list")).content.decode()
        self.assertIn("Working with us", html)
        self.assertIn("Have worked with us", html)
        self.assertIn("Teacher workshops", html)  # bullet stripped, listed as project
        self.assertIn("Since 2023", html)
        self.assertIn("2020–2022", html)
        self.assertNotIn("Secret Partner", html)

    def test_partners_page_filter(self):
        html = self.client.get(reverse("partners:list"), {"show": "past"}).content.decode()
        self.assertIn("Old Corp", html)
        self.assertNotIn("Acme Foundation", html)

    def test_visitors_cannot_manage(self):
        self.assertNotEqual(self.client.get(reverse("partners:manage")).status_code, 200)
        self.client.force_login(User.objects.create_user("stu", password="pw"))
        self.assertNotEqual(self.client.get(reverse("partners:manage")).status_code, 200)
        self.client.post(reverse("partners:delete", args=[self.acme.id]))
        self.assertTrue(Partner.objects.filter(id=self.acme.id).exists())


class AdminPartnerTests(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.admin = User.objects.create_user("boss", password="pw", user_type="admin",
                                              is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)

    def data(self, **over):
        d = {"name": "Kigali Tech Hub", "category": "partner", "status": "current", "start_year": "2024",
             "end_year": "", "description": "Tech hub", "projects": "Coding + English bootcamp",
             "website": "https://hub.example", "logo_url": "", "display_order": "1", "is_visible": "on"}
        d.update(over)
        return d

    def test_add_partner_with_uploaded_logo_visible_to_visitors(self):
        logo = SimpleUploadedFile("hub.png", PNG, content_type="image/png")
        response = self.client.post(reverse("partners:add"), {**self.data(), "logo": logo})
        self.assertRedirects(response, reverse("partners:manage"), fetch_redirect_response=False)
        p = Partner.objects.get()
        self.assertTrue(p.logo.name.startswith("partners/logos/"))
        self.client.logout()
        logo_response = self.client.get(p.logo.url)
        self.assertEqual(logo_response.status_code, 200)  # public, no login needed
        self.assertIn(p.logo.url, self.client.get(reverse("home")).content.decode())

    def test_other_uploads_still_need_login(self):
        self.client.logout()
        response = self.client.get("/media/course_materials/secret.pdf")
        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response["Location"])

    def test_end_year_before_start_rejected(self):
        self.client.post(reverse("partners:add"), self.data(start_year="2024", end_year="2020"))
        self.assertFalse(Partner.objects.exists())

    def test_edit_hide_and_delete(self):
        p = Partner.objects.create(name="Hub")
        self.client.post(reverse("partners:edit", args=[p.id]), self.data(name="Hub Rwanda", status="past"))
        p.refresh_from_db()
        self.assertEqual((p.name, p.status), ("Hub Rwanda", "past"))
        self.client.post(reverse("partners:toggle", args=[p.id]))
        p.refresh_from_db()
        self.assertFalse(p.is_visible)
        self.client.post(reverse("partners:delete", args=[p.id]))
        self.assertFalse(Partner.objects.exists())

    def test_manage_page(self):
        Partner.objects.create(name="Hub", is_visible=False)
        html = self.client.get(reverse("partners:manage")).content.decode()
        self.assertIn("Hub", html)
        self.assertIn("Hidden", html)

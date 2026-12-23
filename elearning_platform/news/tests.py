from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from newsletter.models import Newsletter

from .formatting import render_article
from .models import Article


class FormattingTests(TestCase):
    def test_formatting(self):
        html = render_article("## Title\n\nHello **world** and *you*.\n\n- a\n- b\n\n> quote\n\n"
                              "[site](https://x.example)\n![Team](https://x.example/t.jpg)")
        for piece in ("<h2>Title</h2>", "<strong>world</strong>", "<em>you</em>", "<ul><li>a</li><li>b</li></ul>",
                      "<blockquote>quote</blockquote>", 'href="https://x.example"', '<img src="https://x.example/t.jpg"'):
            self.assertIn(piece, html)

    def test_no_html_or_script_injection(self):
        html = render_article('<script>alert(1)</script>\n[x](javascript:alert(1))\n<img src=x onerror=alert(1)>')
        self.assertNotIn("<script>", html)
        self.assertNotIn("<img src=x", html)
        self.assertNotIn('href="javascript', html)


class PublicNewsTests(TestCase):
    def setUp(self):
        self.pub = Article.objects.create(title="New French course", body="Classes start in **March**.",
                                          category="announcement", status="published")
        self.draft = Article.objects.create(title="Secret draft", body="x")
        self.future = Article.objects.create(title="Future news", body="x", status="published",
                                             published_at=timezone.now() + timedelta(days=3))

    def test_slug_and_publish_date_set_automatically(self):
        self.assertEqual(self.pub.slug, "new-french-course")
        self.assertIsNotNone(self.pub.published_at)
        self.assertIsNone(self.draft.published_at)
        again = Article.objects.create(title="New French course", body="x")
        self.assertEqual(again.slug, "new-french-course-2")

    def test_list_shows_only_live_articles(self):
        html = self.client.get(reverse("news:list")).content.decode()
        self.assertIn("New French course", html)
        self.assertNotIn("Secret draft", html)
        self.assertNotIn("Future news", html)

    def test_home_page_latest_news(self):
        html = self.client.get(reverse("home")).content.decode()
        self.assertIn("Stories and updates from LearningSpot", html)
        self.assertIn("New French course", html)
        self.assertNotIn("Secret draft", html)

    def test_home_hides_section_without_articles(self):
        Article.objects.all().delete()
        self.assertNotIn("Stories and updates from LearningSpot", self.client.get(reverse("home")).content.decode())

    def test_detail_page_renders_formatting_share_and_counts_views_once(self):
        url = self.pub.get_absolute_url()
        response = self.client.get(url)
        self.assertContains(response, "<strong>March</strong>", html=False)
        self.assertContains(response, 'property="og:title"', html=False)
        self.assertContains(response, "wa.me")
        self.client.get(url)
        self.pub.refresh_from_db()
        self.assertEqual(self.pub.views, 1)

    def test_drafts_and_scheduled_hidden_from_visitors(self):
        self.assertEqual(self.client.get(self.draft.get_absolute_url()).status_code, 404)
        self.assertEqual(self.client.get(self.future.get_absolute_url()).status_code, 404)

    def test_search_and_category(self):
        Article.objects.create(title="Tips for speaking", body="practice daily", category="tips", status="published")
        html = self.client.get(reverse("news:list"), {"category": "tips"}).content.decode()
        self.assertIn("Tips for speaking", html)
        self.assertNotIn("New French course", html)
        html = self.client.get(reverse("news:list"), {"q": "march"}).content.decode()
        self.assertIn("New French course", html)
        self.assertNotIn("Tips for speaking", html)

    def test_visitors_cannot_manage(self):
        self.assertNotEqual(self.client.get(reverse("news:manage")).status_code, 200)
        self.client.force_login(User.objects.create_user("stu", password="pw"))
        self.assertNotEqual(self.client.get(reverse("news:add")).status_code, 200)
        self.client.post(reverse("news:delete", args=[self.pub.id]))
        self.assertTrue(Article.objects.filter(id=self.pub.id).exists())


class AdminNewsTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("boss", password="pw", user_type="admin", first_name="Ada",
                                              is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)

    def data(self, **over):
        d = {"title": "Graduation day", "summary": "Our students graduated.", "body": "## Congrats\n\nWell done.",
             "category": "event", "cover_image_url": "", "published_at": "", "slug": "", "save_action": "save"}
        d.update(over)
        return d

    def test_save_draft_then_publish(self):
        self.client.post(reverse("news:add"), self.data())
        a = Article.objects.get()
        self.assertEqual((a.status, a.author), ("draft", self.admin))
        self.assertEqual(self.client.get(a.get_absolute_url()).status_code, 200)  # admin can preview the draft
        self.client.post(reverse("news:edit", args=[a.id]), self.data(save_action="publish"))
        a.refresh_from_db()
        self.assertEqual(a.status, "published")
        self.assertTrue(a.is_live)
        self.client.logout()
        self.assertEqual(self.client.get(a.get_absolute_url()).status_code, 200)

    def test_schedule_and_backdate(self):
        future = (timezone.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
        self.client.post(reverse("news:add"), self.data(save_action="publish", published_at=future))
        a = Article.objects.get()
        self.assertEqual(a.status, "published")
        self.assertFalse(a.is_live)
        self.client.post(reverse("news:edit", args=[a.id]), self.data(save_action="save", published_at="2024-05-01T10:00"))
        a.refresh_from_db()
        self.assertTrue(a.is_live)
        self.assertEqual(a.published_at.year, 2024)

    def test_unpublish(self):
        a = Article.objects.create(title="T", body="b", status="published")
        self.client.post(reverse("news:edit", args=[a.id]), self.data(title="T", slug=a.slug, save_action="unpublish"))
        a.refresh_from_db()
        self.assertEqual(a.status, "draft")

    def test_duplicate_slug_rejected(self):
        Article.objects.create(title="Other", slug="graduation", body="x")
        self.client.post(reverse("news:add"), self.data(slug="graduation"))
        self.assertEqual(Article.objects.count(), 1)

    def test_live_preview(self):
        response = self.client.post(reverse("news:preview_body"), {"body": "**hi**"})
        self.assertContains(response, "<strong>hi</strong>", html=False)

    def test_send_article_as_newsletter(self):
        a = Article.objects.create(title="Graduation day", summary="We graduated.", body="b", status="published")
        response = self.client.post(reverse("news:to_newsletter", args=[a.id]))
        n = Newsletter.objects.get()
        self.assertRedirects(response, reverse("newsletter:detail", args=[n.id]), fetch_redirect_response=False)
        self.assertEqual(n.subject, "Graduation day")
        self.assertIn("We graduated.", n.body)
        self.assertIn(a.get_absolute_url(), n.body)
        self.assertEqual(n.status, "draft")

    def test_manage_and_delete(self):
        a = Article.objects.create(title="Old", body="b")
        self.assertContains(self.client.get(reverse("news:manage")), "Old")
        self.client.post(reverse("news:delete", args=[a.id]))
        self.assertFalse(Article.objects.exists())

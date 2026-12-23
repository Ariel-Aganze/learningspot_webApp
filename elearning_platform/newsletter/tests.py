from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User

from elearning_platform.human_check import CHECKBOX, SALT, TOKEN

from .models import Newsletter, Subscriber


def human(seconds_ago=10, **data):
    """Form data that passes the 'I'm not a robot' check."""
    import time

    from django.core import signing
    data.update({CHECKBOX: "on", TOKEN: signing.dumps(time.time() - seconds_ago, salt=SALT)})
    return data


@override_settings(SITE_URL="https://ls.example")
class SubscribeTests(TestCase):
    def test_footer_signup_creates_subscriber_and_returns_to_page(self):
        response = self.client.post(reverse("newsletter:subscribe"),
                                    human(**{"email": " Ann@Example.com ", "next": "/courses/"}))
        self.assertRedirects(response, "/courses/", fetch_redirect_response=False)
        sub = Subscriber.objects.get()
        self.assertEqual(sub.email, "ann@example.com")
        self.assertTrue(sub.is_active)
        self.assertEqual(sub.source, "footer")

    def test_signup_page(self):
        self.assertEqual(self.client.get(reverse("newsletter:subscribe")).status_code, 200)
        response = self.client.post(reverse("newsletter:subscribe"),
                                    human(**{"email": "bo@example.com", "name": "Bo", "source": "page"}))
        self.assertContains(response, "You're subscribed")
        self.assertEqual(Subscriber.objects.get().name, "Bo")

    def test_footer_box_on_every_page(self):
        self.assertContains(self.client.get(reverse("home")), 'action="/newsletter/subscribe/"')

    def test_duplicate_signup_does_not_duplicate_and_reactivates(self):
        Subscriber.objects.create(email="ann@example.com", is_active=False)
        self.client.post(reverse("newsletter:subscribe"), human(**{"email": "ann@example.com"}))
        self.assertEqual(Subscriber.objects.count(), 1)
        self.assertTrue(Subscriber.objects.get().is_active)

    def test_invalid_email_rejected(self):
        self.client.post(reverse("newsletter:subscribe"), human(**{"email": "not-an-email"}))
        self.assertFalse(Subscriber.objects.exists())

    def test_honeypot(self):
        self.client.post(reverse("newsletter:subscribe"), human(**{"email": "bot@example.com", "website": "x"}))
        self.assertFalse(Subscriber.objects.exists())

    def test_open_redirect_blocked(self):
        response = self.client.post(reverse("newsletter:subscribe"),
                                    human(**{"email": "a@example.com", "next": "https://evil.example/"}))
        self.assertEqual(response["Location"], reverse("newsletter:subscribe"))

    def test_checkbox_required(self):
        data = human(email="a@example.com")
        del data[CHECKBOX]
        response = self.client.post(reverse("newsletter:subscribe"), data)
        self.assertFalse(Subscriber.objects.exists())
        self.assertEqual(response.status_code, 302)

    def test_bot_without_javascript_rejected(self):
        # Ticks the box but has no token (didn't run the page's script).
        self.client.post(reverse("newsletter:subscribe"), {"email": "a@example.com", CHECKBOX: "on"})
        self.assertFalse(Subscriber.objects.exists())

    def test_too_fast_rejected(self):
        self.client.post(reverse("newsletter:subscribe"), human(seconds_ago=0, email="a@example.com"))
        self.assertFalse(Subscriber.objects.exists())

    def test_forged_token_rejected(self):
        self.client.post(reverse("newsletter:subscribe"),
                         {"email": "a@example.com", CHECKBOX: "on", TOKEN: "1700000000"})
        self.assertFalse(Subscriber.objects.exists())

    def test_signup_page_shows_error_when_not_ticked(self):
        response = self.client.post(reverse("newsletter:subscribe"), {"email": "a@example.com", "source": "page"})
        self.assertContains(response, "not a robot")
        self.assertFalse(Subscriber.objects.exists())

    def test_forms_show_the_checkbox(self):
        self.assertContains(self.client.get(reverse("newsletter:subscribe")), 'name="not_a_robot"')
        self.assertContains(self.client.get(reverse("home")), 'name="not_a_robot"', count=2)  # footer + contact

    def test_unsubscribe_needs_click(self):
        sub = Subscriber.objects.create(email="ann@example.com")
        url = reverse("newsletter:unsubscribe", args=[sub.token])
        self.assertContains(self.client.get(url), "Unsubscribe from LearningSpot updates?")
        sub.refresh_from_db()
        self.assertTrue(sub.is_active)  # link scanners opening the URL don't unsubscribe
        self.assertContains(self.client.post(url), "You're unsubscribed")
        sub.refresh_from_db()
        self.assertFalse(sub.is_active)


@override_settings(SITE_URL="https://ls.example")
class SendingTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("boss", email="boss@example.com", password="pw",
                                              user_type="admin", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.ann = Subscriber.objects.create(email="ann@example.com")
        self.bo = Subscriber.objects.create(email="bo@example.com")
        Subscriber.objects.create(email="gone@example.com", is_active=False)

    def draft(self):
        self.client.post(reverse("newsletter:compose"),
                         {"subject": "New French course", "body": "Hello,\n\nClasses start soon: https://ls.example/courses/"})
        return Newsletter.objects.get()

    def test_compose_saves_draft_and_previews(self):
        n = self.draft()
        self.assertEqual(n.status, "draft")
        self.assertEqual(n.created_by, self.admin)
        self.assertContains(self.client.get(reverse("newsletter:detail", args=[n.id])), "Send to 2 subscribers")
        preview = self.client.get(reverse("newsletter:preview", args=[n.id]))
        self.assertContains(preview, "Classes start soon")
        self.assertEqual(preview["X-Frame-Options"], "SAMEORIGIN")  # can be shown in the detail page

    def test_send_test_only_to_admin(self):
        n = self.draft()
        mail.outbox.clear()
        self.client.post(reverse("newsletter:send_test", args=[n.id]), {"email": "boss@example.com"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["boss@example.com"])
        self.assertTrue(mail.outbox[0].subject.startswith("[TEST]"))
        n.refresh_from_db()
        self.assertEqual(n.status, "draft")

    def test_send_goes_to_each_active_subscriber_with_own_unsubscribe_link(self):
        n = self.draft()
        mail.outbox.clear()
        self.client.post(reverse("newsletter:send", args=[n.id]))
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["ann@example.com", "bo@example.com"])
        for m in mail.outbox:
            self.assertEqual(len(m.to), 1)  # nobody sees other subscribers' addresses
            sub = Subscriber.objects.get(email=m.to[0])
            link = "https://ls.example" + reverse("newsletter:unsubscribe", args=[sub.token])
            self.assertIn(link, m.body)
            self.assertIn(link, m.alternatives[0][0])
            self.assertEqual(m.subject, "New French course")
        n.refresh_from_db()
        self.assertEqual((n.status, n.sent_count, n.failed_count), ("sent", 2, 0))

    def test_cannot_send_twice_or_edit_after_sending(self):
        n = self.draft()
        self.client.post(reverse("newsletter:send", args=[n.id]))
        mail.outbox.clear()
        self.client.post(reverse("newsletter:send", args=[n.id]))
        self.assertEqual(len(mail.outbox), 0)
        self.client.post(reverse("newsletter:edit", args=[n.id]), {"subject": "Changed", "body": "x"})
        n.refresh_from_db()
        self.assertEqual(n.subject, "New French course")

    def test_admin_can_unsubscribe_and_export(self):
        self.client.post(reverse("newsletter:subscriber_toggle", args=[self.ann.id]))
        self.ann.refresh_from_db()
        self.assertFalse(self.ann.is_active)
        csv = self.client.get(reverse("newsletter:export")).content.decode()
        self.assertIn("bo@example.com", csv)
        self.assertNotIn("ann@example.com", csv)
        self.assertNotIn("gone@example.com", csv)

    def test_manage_page_lists_subscribers(self):
        html = self.client.get(reverse("newsletter:manage") + "?tab=subscribers").content.decode()
        self.assertIn("ann@example.com", html)

    def test_visitors_and_students_cannot_manage_or_send(self):
        n = self.draft()
        self.client.logout()
        self.assertNotEqual(self.client.get(reverse("newsletter:manage")).status_code, 200)
        self.client.force_login(User.objects.create_user("stu", password="pw"))
        self.assertNotEqual(self.client.get(reverse("newsletter:manage")).status_code, 200)
        self.client.post(reverse("newsletter:send", args=[n.id]))
        n.refresh_from_db()
        self.assertEqual(n.status, "draft")

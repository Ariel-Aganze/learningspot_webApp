import time

from django.core import mail, signing
from django.test import TestCase
from django.urls import reverse

from elearning_platform.human_check import CHECKBOX, SALT, TOKEN


class ContactFormTests(TestCase):
    def data(self, human=True, **over):
        d = {"first_name": "Ann", "last_name": "Lee", "email": "ann@example.com", "phone": "",
             "subject": "general_inquiry", "message": "Hello!", "consent": "on"}
        if human:
            d.update({CHECKBOX: "on", TOKEN: signing.dumps(time.time() - 10, salt=SALT)})
        d.update(over)
        return d

    def test_human_message_is_sent(self):
        response = self.client.post(reverse("home"), self.data())
        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Hello!", mail.outbox[0].body)

    def test_without_checkbox_nothing_sent(self):
        response = self.client.post(reverse("home"), self.data(human=False))
        self.assertContains(response, "not a robot")
        self.assertEqual(len(mail.outbox), 0)

    def test_bot_too_fast_nothing_sent(self):
        self.client.post(reverse("home"), self.data(**{TOKEN: signing.dumps(time.time(), salt=SALT)}))
        self.assertEqual(len(mail.outbox), 0)

    def test_honeypot_nothing_sent(self):
        response = self.client.post(reverse("home"), self.data(website="http://spam.example"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 0)

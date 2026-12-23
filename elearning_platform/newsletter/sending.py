"""Build and send newsletter emails."""
import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .models import Newsletter, Subscriber

logger = logging.getLogger(__name__)


def _site_url():
    return getattr(settings, "SITE_URL", "").rstrip("/")


def build_message(newsletter, email, token=None, connection=None, is_test=False):
    unsubscribe_url = (f"{_site_url()}{reverse('newsletter:unsubscribe', args=[token])}" if token else "")
    context = {
        "newsletter": newsletter,
        "unsubscribe_url": unsubscribe_url,
        "site_url": _site_url(),
        "is_test": is_test,
    }
    text = render_to_string("newsletter/email.txt", context)
    html = render_to_string("newsletter/email.html", context)
    subject = f"[TEST] {newsletter.subject}" if is_test else newsletter.subject
    headers = {}
    if unsubscribe_url:
        headers["List-Unsubscribe"] = f"<{unsubscribe_url}>"
    msg = EmailMultiAlternatives(subject, text, settings.DEFAULT_FROM_EMAIL, [email],
                                 connection=connection, headers=headers)
    msg.attach_alternative(html, "text/html")
    return msg


def send_test(newsletter, email):
    build_message(newsletter, email, is_test=True).send()


def send_newsletter(newsletter_id):
    """Send to every active subscriber. Returns (sent, failed), or None if already sent/sending."""
    # Claim the draft so a double click cannot send it twice.
    with transaction.atomic():
        claimed = Newsletter.objects.filter(id=newsletter_id, status="draft").update(status="sending")
    if not claimed:
        return None

    newsletter = Newsletter.objects.get(id=newsletter_id)
    sent = failed = 0
    connection = get_connection()
    try:
        connection.open()
        for sub in Subscriber.objects.filter(is_active=True).only("email", "token").iterator():
            try:
                build_message(newsletter, sub.email, sub.token, connection=connection).send()
                sent += 1
            except Exception:
                failed += 1
                logger.exception("Newsletter %s: could not send to subscriber %s", newsletter.id, sub.id)
    finally:
        try:
            connection.close()
        except Exception:
            pass
        Newsletter.objects.filter(id=newsletter.id).update(
            status="sent", sent_at=timezone.now(), sent_count=sent, failed_count=failed)
    return sent, failed

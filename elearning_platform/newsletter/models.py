import uuid

from django.conf import settings
from django.db import models


class Subscriber(models.Model):
    """A visitor who asked to receive LearningSpot news and updates."""

    email = models.EmailField(unique=True)
    name = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    source = models.CharField(max_length=50, blank=True, help_text="Where they signed up (footer, page…)")
    subscribed_at = models.DateTimeField(auto_now_add=True)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-subscribed_at"]

    def __str__(self):
        return self.email


class Newsletter(models.Model):
    """An update written by an admin and emailed to every active subscriber."""

    STATUS_CHOICES = (
        ("draft", "Draft"),
        ("sending", "Sending"),
        ("sent", "Sent"),
    )

    subject = models.CharField(max_length=200)
    body = models.TextField(help_text="Plain text. Blank lines start a new paragraph; links become clickable.")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="draft")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="newsletters")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.subject

import math

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


class Article(models.Model):
    """A news article / update published on the website."""

    STATUS_CHOICES = (("draft", "Draft"), ("published", "Published"))
    CATEGORY_CHOICES = (
        ("news", "News"),
        ("announcement", "Announcement"),
        ("event", "Event"),
        ("story", "Success story"),
        ("tips", "Learning tips"),
        ("partnership", "Partnership"),
    )

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True,
                            help_text="Web address of the article. Filled in from the title if empty.")
    summary = models.CharField(max_length=300, blank=True,
                               help_text="One or two sentences shown in article lists and link previews.")
    body = models.TextField()
    cover_image = models.ImageField(upload_to="news/covers/", blank=True)
    cover_image_url = models.URLField(blank=True, help_text="Or paste a link to an image.")
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="news")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="articles")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="draft")
    is_featured = models.BooleanField(default=False, help_text="Show first on the News page.")
    published_at = models.DateTimeField(null=True, blank=True,
                                        help_text="Publication date shown on the article. Set automatically when published.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    views = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-published_at", "-created_at"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:200] or "article"
            slug, n = base, 2
            while Article.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        if self.status == "published" and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("news:detail", args=[self.slug])

    @property
    def is_live(self):
        return self.status == "published" and self.published_at and self.published_at <= timezone.now()

    @property
    def cover_src(self):
        return self.cover_image.url if self.cover_image else self.cover_image_url

    @property
    def reading_minutes(self):
        return max(1, math.ceil(len(self.body.split()) / 200))

    @property
    def excerpt(self):
        if self.summary:
            return self.summary
        from .formatting import plain_text
        text = plain_text(self.body)
        return text[:220].rsplit(" ", 1)[0] + "…" if len(text) > 220 else text

    @classmethod
    def live(cls):
        return cls.objects.filter(status="published", published_at__lte=timezone.now())

from django.core.exceptions import ValidationError
from django.db import models


class Partner(models.Model):
    """An organization that has worked, or is working, with LearningSpot."""

    STATUS_CHOICES = (
        ("current", "Currently working with us"),
        ("past", "Worked with us"),
    )
    CATEGORY_CHOICES = (
        ("partner", "Partner"),
        ("client", "Client"),
        ("sponsor", "Sponsor / Funder"),
        ("government", "Government"),
        ("ngo", "NGO"),
        ("education", "Education"),
        ("company", "Company"),
        ("other", "Other"),
    )

    name = models.CharField(max_length=150)
    logo = models.ImageField(upload_to="partners/logos/", blank=True,
                             help_text="Upload a logo (PNG or JPG; a transparent PNG looks best).")
    logo_url = models.URLField(blank=True, help_text="Or paste a link to the logo image.")
    website = models.URLField(blank=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="partner")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="current")
    description = models.TextField(blank=True, max_length=600, help_text="Who they are, in one or two sentences.")
    projects = models.TextField(blank=True, help_text="Projects we did together. One per line.")
    start_year = models.PositiveSmallIntegerField(null=True, blank=True)
    end_year = models.PositiveSmallIntegerField(null=True, blank=True)
    display_order = models.PositiveIntegerField(default=0, help_text="Lower numbers are shown first.")
    is_visible = models.BooleanField(default=True, help_text="Show on the website.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self):
        return self.name

    def clean(self):
        if self.start_year and self.end_year and self.end_year < self.start_year:
            raise ValidationError({"end_year": "The end year cannot be before the start year."})
        for field in ("start_year", "end_year"):
            year = getattr(self, field)
            if year and not 1950 <= year <= 2100:
                raise ValidationError({field: "Enter a year like 2023."})

    @property
    def logo_src(self):
        if self.logo:
            return self.logo.url
        return self.logo_url

    @property
    def project_list(self):
        return [line.strip(" -•\t") for line in self.projects.splitlines() if line.strip(" -•\t")]

    @property
    def years(self):
        if self.start_year and self.end_year and self.start_year != self.end_year:
            return f"{self.start_year}–{self.end_year}"
        if self.start_year and self.status == "current":
            return f"Since {self.start_year}"
        return str(self.start_year or self.end_year or "")

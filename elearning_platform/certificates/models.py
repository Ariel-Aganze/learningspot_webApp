import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I


def new_code():
    while True:
        raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        code = f"LS-{raw[:4]}-{raw[4:]}"
        if not Certificate.objects.filter(code=code).exists():
            return code


class CertificateProgram(models.Model):
    """Certificate settings for one course."""
    RULE_WORK = "work"
    RULE_PERIOD = "period"
    RULE_MANUAL = "manual"
    RULE_CHOICES = (
        (RULE_WORK, "Finishes all course work"),
        (RULE_PERIOD, "Study period ends"),
        (RULE_MANUAL, "Added by hand only"),
    )

    course = models.OneToOneField("courses.Course", on_delete=models.CASCADE, related_name="certificate_program")
    enabled = models.BooleanField(default=True)
    rule = models.CharField(max_length=10, choices=RULE_CHOICES, default=RULE_WORK)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Certificates for {self.course}"


class Signature(models.Model):
    """A teacher's or admin's signature, cleaned up to a transparent PNG.

    Stored in the database (not on disk) so it survives redeploys.
    """
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="certificate_signature")
    image = models.BinaryField()
    title = models.CharField(max_length=80, blank=True, help_text="Shown under the name, e.g. 'English teacher'.")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Signature of {self.user}"


class Certificate(models.Model):
    PENDING = "pending"
    ISSUED = "issued"
    REVOKED = "revoked"
    DISMISSED = "dismissed"
    STATUS_CHOICES = (
        (PENDING, "Ready to issue"),
        (ISSUED, "Issued"),
        (REVOKED, "Revoked"),
        (DISMISSED, "Dismissed"),
    )
    SOURCE_CHOICES = (("auto", "Completion detected"), ("manual", "Added by an admin"))

    code = models.CharField(max_length=20, unique=True, editable=False)
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="certificates")
    course = models.ForeignKey("courses.Course", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="certificates")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING)
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES, default="auto")

    # What the certificate says (editable by an admin until it is issued).
    student_name = models.CharField(max_length=150)
    course_title = models.CharField(max_length=200)
    level = models.CharField(max_length=80, blank=True, help_text="Optional line, e.g. 'Intermediate level'.")
    completed_on = models.DateField()

    # Who signs. Names, titles and signatures are copied when it is issued,
    # so later changes never alter an issued certificate.
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="certificates_as_teacher")
    signer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="certificates_as_signer")
    teacher_name = models.CharField(max_length=150, blank=True)
    teacher_title = models.CharField(max_length=80, blank=True)
    teacher_signature = models.BinaryField(null=True, blank=True)
    signer_name = models.CharField(max_length=150, blank=True)
    signer_title = models.CharField(max_length=80, blank=True)
    signer_signature = models.BinaryField(null=True, blank=True)

    issued_at = models.DateTimeField(null=True, blank=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="certificates_issued")
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="certificates_revoked")
    revoked_reason = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="certificates_created")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "course"], condition=Q(status__in=["pending", "issued"]),
                name="one_open_certificate_per_student_course",
            ),
        ]

    def __str__(self):
        return f"{self.code} – {self.student_name} – {self.course_title}"

    def save(self, *args, **kwargs):
        if not self.code:
            self.code = new_code()
        super().save(*args, **kwargs)

    @property
    def is_pending(self):
        return self.status == self.PENDING

    @property
    def is_issued(self):
        return self.status == self.ISSUED

    @property
    def is_revoked(self):
        return self.status == self.REVOKED

    @property
    def issued_on(self):
        return timezone.localtime(self.issued_at).date() if self.issued_at else None

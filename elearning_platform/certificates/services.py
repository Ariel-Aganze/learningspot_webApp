"""Certificates: who has earned one, preparing them, issuing and revoking."""
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from .models import Certificate, CertificateProgram, Signature
from .render import CertificateArt

logger = logging.getLogger("certificates")

OPEN = (Certificate.PENDING, Certificate.ISSUED)
DEFAULT_TITLES = {"teacher": "Course teacher", "signer": "For LearningSpot"}


def is_admin(user):
    return user.is_authenticated and (
        user.is_staff or user.is_superuser or getattr(user, "user_type", "") == "admin")


def can_sign(user):
    return user.is_authenticated and (is_admin(user) or getattr(user, "user_type", "") == "teacher")


def display_name(user):
    return (user.get_full_name() or "").strip() or user.username


def certificate_name(user):
    """The name as it should read on a certificate: 'MAHIRWE Raissa' → 'Mahirwe Raissa'."""
    words = display_name(user).split()
    return " ".join(w.capitalize() if len(w) > 1 and w.isupper() else w for w in words)


def signature_of(user):
    if user is None:
        return None
    return Signature.objects.filter(user=user).first()


def default_title(user, role):
    sig = signature_of(user)
    if sig and sig.title:
        return sig.title
    return DEFAULT_TITLES[role]


def admins_who_can_sign():
    from accounts.models import User
    from django.db.models import Q
    return (User.objects.filter(Q(is_staff=True) | Q(is_superuser=True) | Q(user_type="admin"), is_active=True,
                                certificate_signature__isnull=False)
            .order_by("first_name", "last_name", "username"))


def teachers_who_can_sign():
    from accounts.models import User
    return (User.objects.filter(user_type="teacher", is_active=True, certificate_signature__isnull=False)
            .order_by("first_name", "last_name", "username"))


# --- Completion ---------------------------------------------------------------------

def level_for(student, course):
    if not course.has_levels:
        return ""
    from subscriptions.models import MonthlySubscription
    sub = MonthlySubscription.objects.filter(student=student, course=course).order_by("-created_at").first()
    return f"{sub.get_proficiency_level_display()} level" if sub and sub.proficiency_level else ""


def completions(program):
    """{student_id: completion date} for students who meet the program's rule."""
    from accounts.models import CoursePeriod
    from courses.models import CourseAccess, CourseProgress

    course = program.course
    found = {}
    if program.rule == CertificateProgram.RULE_WORK:
        rows = list(CourseAccess.objects.filter(course=course, completed_at__isnull=False)
                    .values_list("student_id", "completed_at"))
        rows += list(CourseProgress.objects.filter(course=course, status="completed", completed_at__isnull=False)
                     .values_list("user_id", "completed_at"))
        for student_id, when in rows:
            day = timezone.localtime(when).date()
            if student_id not in found or day < found[student_id]:
                found[student_id] = day
    elif program.rule == CertificateProgram.RULE_PERIOD:
        today = timezone.localdate()
        for student_id, end in CoursePeriod.objects.filter(course=course, end_date__lt=today).values_list(
                "student_id", "end_date"):
            found[student_id] = end
    return found


def create(student, course, completed_on, source="manual", created_by=None):
    """A certificate ready for an admin to issue. Returns (certificate, created)."""
    from accounts.teaching import teacher_for

    existing = Certificate.objects.filter(student=student, course=course, status__in=OPEN).first()
    if existing:
        return existing, False
    try:
        with transaction.atomic():
            cert = Certificate.objects.create(
                student=student, course=course, source=source, created_by=created_by,
                student_name=certificate_name(student), course_title=course.title,
                level=level_for(student, course), completed_on=completed_on,
                teacher=teacher_for(student, course),
            )
    except IntegrityError:  # created at the same moment by another request
        return Certificate.objects.get(student=student, course=course, status__in=OPEN), False
    return cert, True


def prepare(student, course, completed_on):
    """Called when the system sees a completion. Never re-creates a certificate
    an admin dismissed or revoked."""
    program = CertificateProgram.objects.filter(course=course, enabled=True).first()
    if not program or program.rule == CertificateProgram.RULE_MANUAL:
        return None
    if getattr(student, "user_type", "") != "student":
        return None
    if Certificate.objects.filter(student=student, course=course).exists():
        return None
    cert, _created = create(student, course, completed_on, source="auto")
    return cert


def scan():
    """Prepare certificates for every completion not yet handled. Returns how many were created."""
    from accounts.models import User

    created = 0
    programs = (CertificateProgram.objects.filter(enabled=True).exclude(rule=CertificateProgram.RULE_MANUAL)
                .select_related("course"))
    for program in programs:
        found = completions(program)
        if not found:
            continue
        handled = set(Certificate.objects.filter(course=program.course).values_list("student_id", flat=True))
        todo = [sid for sid in found if sid not in handled]
        for student in User.objects.filter(id__in=todo, user_type="student"):
            _cert, was_created = create(student, program.course, found[student.id], source="auto")
            created += int(was_created)
    return created


# --- Issuing ------------------------------------------------------------------------

def problems(cert):
    """What stops this certificate from being issued (list of sentences)."""
    issues = []
    if not cert.student_name.strip():
        issues.append("The student's name is empty.")
    if not cert.course_title.strip():
        issues.append("The course title is empty.")
    if cert.teacher and not signature_of(cert.teacher):
        issues.append(f"{display_name(cert.teacher)} (teacher) hasn't uploaded a signature yet. "
                      "Ask them to add one, choose another teacher, or issue without a teacher.")
    if not cert.signer:
        issues.append("Choose who signs for LearningSpot.")
    elif not signature_of(cert.signer):
        issues.append(f"{display_name(cert.signer)} hasn't uploaded a signature yet.")
    return issues


def issue(cert, admin, request=None):
    """Deliver the certificate. Copies names and signatures so it never changes again."""
    if not cert.is_pending:
        raise ValueError("Only certificates waiting to be issued can be issued.")
    found = problems(cert)
    if found:
        raise ValueError(found[0])
    if cert.teacher:
        sig = signature_of(cert.teacher)
        cert.teacher_name = display_name(cert.teacher)
        cert.teacher_title = default_title(cert.teacher, "teacher")
        cert.teacher_signature = bytes(sig.image)
    else:
        cert.teacher_name = cert.teacher_title = ""
        cert.teacher_signature = None
    sig = signature_of(cert.signer)
    cert.signer_name = display_name(cert.signer)
    cert.signer_title = default_title(cert.signer, "signer")
    cert.signer_signature = bytes(sig.image)
    cert.status = Certificate.ISSUED
    cert.issued_at = timezone.now()
    cert.issued_by = admin
    cert.save()
    notify_student(cert, request)
    return cert


def revoke(cert, admin, reason):
    cert.status = Certificate.REVOKED
    cert.revoked_at = timezone.now()
    cert.revoked_by = admin
    cert.revoked_reason = reason[:255]
    cert.save(update_fields=["status", "revoked_at", "revoked_by", "revoked_reason", "updated_at"])
    return cert


def dismiss(cert, admin):
    cert.status = Certificate.DISMISSED
    cert.revoked_at = timezone.now()
    cert.revoked_by = admin
    cert.save(update_fields=["status", "revoked_at", "revoked_by", "updated_at"])
    return cert


def absolute(path, request=None):
    if request is not None:
        return request.build_absolute_uri(path)
    return getattr(settings, "SITE_URL", "").rstrip("/") + path


def verify_url(cert, request=None):
    return absolute(reverse("certificates:verify_code", args=[cert.code]), request)


def notify_student(cert, request=None):
    email = cert.student.email
    if not email:
        return
    portal = absolute(reverse("certificates:mine"), request)
    body = (
        f"Hello {cert.student_name},\n\n"
        f"Congratulations! Your certificate for {cert.course_title} is ready.\n\n"
        f"Download it from your LearningSpot account: {portal}\n\n"
        f"Certificate number: {cert.code}\n"
        f"Anyone can check it is genuine here: {verify_url(cert, request)}\n\n"
        "Well done, and keep learning!\nThe LearningSpot team"
    )
    try:
        send_mail(f"Your LearningSpot certificate: {cert.course_title}", body,
                  settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False)
    except Exception:  # the certificate is issued even if the email fails
        logger.exception("Could not email certificate %s", cert.code)


# --- Drawing ------------------------------------------------------------------------

def art_for(cert, request=None, watermark=None):
    """What to draw. Issued certificates use the copied names and signatures;
    others show the current ones."""
    if cert.is_issued or (cert.is_revoked and cert.issued_at):
        art = CertificateArt(
            student_name=cert.student_name, course_title=cert.course_title, level=cert.level,
            completed_on=cert.completed_on, code=cert.code, issued_on=cert.issued_on,
            verify_url=verify_url(cert, request),
            teacher_name=cert.teacher_name, teacher_title=cert.teacher_title,
            teacher_signature=bytes(cert.teacher_signature) if cert.teacher_signature else None,
            signer_name=cert.signer_name, signer_title=cert.signer_title,
            signer_signature=bytes(cert.signer_signature) if cert.signer_signature else None,
        )
    else:
        teacher_sig = signature_of(cert.teacher)
        signer_sig = signature_of(cert.signer)
        art = CertificateArt(
            student_name=cert.student_name, course_title=cert.course_title, level=cert.level,
            completed_on=cert.completed_on, code="", issued_on=timezone.localdate(), verify_url="",
            teacher_name=display_name(cert.teacher) if cert.teacher else "",
            teacher_title=default_title(cert.teacher, "teacher") if cert.teacher else "",
            teacher_signature=bytes(teacher_sig.image) if teacher_sig else None,
            signer_name=display_name(cert.signer) if cert.signer else "LearningSpot",
            signer_title=default_title(cert.signer, "signer") if cert.signer else "",
            signer_signature=bytes(signer_sig.image) if signer_sig else None,
        )
    if watermark is None:
        watermark = "" if cert.is_issued else ("REVOKED" if cert.is_revoked else "PREVIEW")
    art.watermark = watermark
    return art

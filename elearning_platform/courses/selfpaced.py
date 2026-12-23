"""Self-paced (pre-recorded) courses: access, progress and embeddable links."""
import re
from urllib.parse import parse_qs, urlparse


def is_staff_like(user):
    return user.is_authenticated and (
        user.is_staff or user.is_superuser or getattr(user, "user_type", "") in ("admin", "teacher")
    )


def has_deadline(course):
    return bool(course.is_self_paced and course.access_days and not course.charge_monthly_fee)


def current_access(user, course):
    """The student's latest access period for the course, or None."""
    if not user.is_authenticated:
        return None
    from .models import CourseAccess
    return CourseAccess.objects.filter(student=user, course=course).first()


def grant_access(student, course, granted_by=None):
    """Start an access period (on enrollment / approved payment / renewal).

    Keeps the current period if it is still running; starts a new one after
    an expired period. Without a deadline the period never expires.
    """
    from datetime import timedelta

    from django.utils import timezone

    from .models import CourseAccess

    if not course.is_self_paced:
        return None
    access = current_access(student, course)
    if access and not access.is_expired:
        return access
    now = timezone.now()
    return CourseAccess.objects.create(
        student=student, course=course, started_at=now, granted_by=granted_by,
        expires_at=now + timedelta(days=course.access_days) if has_deadline(course) else None,
    )


def mark_completed(student, course):
    """Finishing every lesson in time makes the access permanent."""
    from django.utils import timezone

    access = current_access(student, course)
    if access and not access.completed_at and not access.is_expired:
        access.completed_at = timezone.now()
        access.save(update_fields=["completed_at"])
    return access


def deadline_expired(user, course):
    """True when the student's time to finish ran out (they must pay again)."""
    access = current_access(user, course)
    return bool(access and access.is_expired)


def can_access_content(user, course):
    """Can this user open the (non-preview) lessons of the course?"""
    if not user.is_authenticated:
        return False
    if is_staff_like(user):
        return True
    profile = getattr(user, "student_profile", None)
    if profile and profile.organization_id and profile.has_active_training:
        from accounts.models import StudentCourseAssignment
        if StudentCourseAssignment.objects.filter(student=user, course=course, is_active=True).exists():
            return True
    from subscriptions.utils import check_course_access
    has_access, _reason, _subscription = check_course_access(user, course)
    if has_access and course.is_self_paced and deadline_expired(user, course):
        return False
    return has_access


def can_open_lesson(user, lesson):
    return lesson.is_preview or can_access_content(user, lesson.module.course)


def course_lessons(course):
    """All lessons of the course, in learning order."""
    from .models import Lesson
    return list(
        Lesson.objects.filter(module__course=course)
        .select_related("module")
        .order_by("module__order", "module__id", "order", "id")
    )


def progress_for(user, course, lessons=None):
    """{'done', 'total', 'percent', 'completed_ids', 'next_lesson'} for a student."""
    from .models import LessonProgress
    lessons = course_lessons(course) if lessons is None else lessons
    completed = set()
    if user.is_authenticated and lessons:
        completed = set(LessonProgress.objects.filter(
            student=user, lesson__in=lessons).values_list("lesson_id", flat=True))
    total = len(lessons)
    done = sum(1 for lesson in lessons if lesson.id in completed)
    next_lesson = next((lesson for lesson in lessons if lesson.id not in completed), lessons[0] if lessons else None)
    return {
        "done": done,
        "total": total,
        "percent": round(100 * done / total) if total else 0,
        "completed_ids": completed,
        "next_lesson": next_lesson,
        "finished": total > 0 and done == total,
    }


def total_minutes(lessons):
    return sum(lesson.duration_minutes or 0 for lesson in lessons)


# --- Embeds -------------------------------------------------------------------

_YT_ID = re.compile(r"^[\w-]{6,20}$")


def embed_url(url):
    """Turn a share link into an embeddable player URL, or None if not embeddable."""
    if not url:
        return None
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https"):
        return None
    host = (parsed.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    path = parsed.path

    if host in ("youtube.com", "youtube-nocookie.com"):
        video = parse_qs(parsed.query).get("v", [None])[0]
        if not video:
            match = re.match(r"^/(?:embed|shorts|live)/([\w-]+)", path)
            video = match.group(1) if match else None
        if video and _YT_ID.match(video):
            return f"https://www.youtube-nocookie.com/embed/{video}?rel=0"
    if host == "youtu.be":
        video = path.strip("/").split("/")[0]
        if _YT_ID.match(video or ""):
            return f"https://www.youtube-nocookie.com/embed/{video}?rel=0"
    if host in ("vimeo.com", "player.vimeo.com"):
        match = re.search(r"/(\d+)(?:/([0-9a-f]+))?", path)
        if match:
            extra = f"?h={match.group(2)}" if match.group(2) else ""
            return f"https://player.vimeo.com/video/{match.group(1)}{extra}"
    if host == "drive.google.com":
        match = re.search(r"/file/d/([\w-]+)", path) or re.search(r"[?&]id=([\w-]+)", "?" + parsed.query)
        if match:
            return f"https://drive.google.com/file/d/{match.group(1)}/preview"
    if host == "docs.google.com":
        match = re.match(r"^/(document|presentation|spreadsheets|forms)/d/([\w-]+)", path)
        if match:
            kind, doc_id = match.groups()
            if kind == "presentation":
                return f"https://docs.google.com/presentation/d/{doc_id}/embed?start=false&loop=false"
            if kind == "forms":
                return f"https://docs.google.com/forms/d/{doc_id}/viewform?embedded=true"
            return f"https://docs.google.com/{kind}/d/{doc_id}/preview"
    if host == "loom.com":
        match = re.match(r"^/(?:share|embed)/([0-9a-f]+)", path)
        if match:
            return f"https://www.loom.com/embed/{match.group(1)}"
    return None

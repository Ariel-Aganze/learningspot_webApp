"""What the assistant knows: facts taken from the LearningSpot database.

Public facts (courses, prices, enrollment, organization programs) are the
same for everyone. Student facts describe one student's courses, progress,
deadlines and payments. No names, emails, phone numbers or grades are sent.
"""
import logging
from datetime import timedelta

from django.core.cache import cache
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.html import strip_tags

logger = logging.getLogger(__name__)

PAY_STEP = ("3. Free courses open straight away. If there is a registration fee, the enrollment page shows the "
            "payment instructions (MTN Mobile Money or bank); the student pays, uploads a screenshot of the proof "
            "of payment, and the team confirms it, usually within a day.")


def _online():
    """True when students pay online instead of uploading proof."""
    from payments.gateway import is_configured
    return is_configured()


CONTACT = {
    "phone": "+250 796 954 367",
    "email": "learningspotltd@gmail.com",
    "office": "Kigali, Rwanda",
    "hours": "Monday to Friday, 8AM to 6PM",
}

PUBLIC_CACHE_KEY = "assistant:public-facts:v1"
PUBLIC_CACHE_SECONDS = 300
MAX_COURSES = 40


def _url(name, *args):
    try:
        return reverse(name, args=args)
    except NoReverseMatch:
        return ""


def _short(text, limit=350):
    text = " ".join(strip_tags(text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def rwf(amount):
    if amount is None:
        return "not set"
    return f"{int(amount):,} RWF"


def _date(value):
    return value.strftime("%a %d %b %Y") if value else ""


def _course_pricing(course):
    parts = []
    if course.charge_registration_fee:
        parts.append(f"one-time registration fee {rwf(course.registration_fee)}")
    else:
        parts.append("no registration fee")
    if not course.charge_monthly_fee:
        parts.append("no monthly fee")
    elif not course.has_levels:
        parts.append(f"monthly fee {rwf(course.flat_monthly_price)}")
    else:
        levels = [f"{lv.get_level_display()} {rwf(lv.price)}" for lv in course.levels.all()]
        parts.append("monthly fee by level: " + (", ".join(levels) if levels else "set after the placement test"))
    return "; ".join(parts)


def _course_lines(course, certificate_courses):
    kind = "self-paced (recorded lessons, no teacher)" if course.is_self_paced else "teacher-led (a teacher, live classes, assignments and quizzes)"
    lines = [f"### {course.title}", f"- Page: {course.get_absolute_url()}", f"- Type: {kind}"]
    lines.append("- Price: FREE" if course.is_free else f"- Price: {_course_pricing(course)}")
    if course.has_placement_test:
        lines.append("- Placement test: yes, it sets the student's level")
    if course.is_self_paced and course.access_days:
        lines.append(f"- Time to finish: {course.access_days} days after enrolling (finish in time to keep access forever)")
    if course.id in certificate_courses:
        lines.append("- Certificate: yes, on completion")
    summary = _short(course.overview or course.description)
    if summary:
        lines.append(f"- About: {summary}")
    return lines


def _build_public_facts():
    from courses.models import Course
    try:
        from certificates.models import CertificateProgram
        certificate_courses = set(CertificateProgram.objects.filter(enabled=True).values_list("course_id", flat=True))
    except Exception:
        certificate_courses = set()

    courses = list(Course.objects.filter(is_active=True, is_organization_program=False)
                   .prefetch_related("levels").order_by("title")[:MAX_COURSES])
    programs = list(Course.objects.filter(is_active=True, is_organization_program=True).order_by("title")[:MAX_COURSES])

    lines = [
        "## About LearningSpot",
        "LearningSpot is an e-learning company in Kigali, Rwanda. It teaches English fluency, digital and "
        "professional skills through self-paced courses, teacher-led courses and training programs for "
        "organizations. All prices are in Rwandan francs (RWF). It works in any browser, on phone or computer.",
        "",
        "## Contact",
        f"Phone/WhatsApp: {CONTACT['phone']} · Email: {CONTACT['email']} · Office: {CONTACT['office']} · "
        f"Hours: {CONTACT['hours']}",
        "",
        "## Useful pages",
        f"- All courses: {_url('course_list')}",
        f"- Create a free account: {_url('signup')}",
        f"- Log in: {_url('login')}",
        f"- Forgot password: {_url('forgot_password')}",
        f"- Programs for organizations: {_url('organization_programs')}",
        f"- Check that a certificate is genuine: {_url('certificates:verify')}",
        f"- Contact form: {_url('home')}#contact",
        "",
        "## How to enroll (individuals)",
        "1. Create a free account and log in.",
        "2. Open the course page and click Enroll.",
        PAY_STEP if not _online() else
        "3. Free courses open straight away. If there is a registration fee, the student pays it online on "
        "the enrollment page with Mobile Money (MTN MoMo, Airtel Money) or a card, on a secure "
        "payment page. Access is given automatically as soon as the payment goes through; no screenshot is needed.",
        "4. Only after the registration fee is confirmed (or straight away for courses without one): courses "
        "with levels start with a placement test that sets the level (Beginner, Intermediate or Advanced) and "
        "so the monthly price.",
        ("5. Courses with a monthly fee: each month the student pays online (Mobile Money or card) from the "
         "Payments page in the student portal; the subscription updates automatically. " if _online() else
         "5. Courses with a monthly fee: each month the student uploads the proof of payment on the Payments "
         "page (in the student portal). ") +
        "If a payment is late there is a short grace period, then access is paused until the payment is made.",
        "Teacher-led: a teacher is assigned, schedules classes (with a meeting link), gives assignments and "
        "quizzes. Self-paced: recorded videos, audio, readings and documents to follow anytime; progress is saved.",
        "",
        "## Certificates",
        "Courses with certificates give one when the student completes the course. The team checks and issues "
        "it; the student gets an email and downloads the PDF from Certificates in the portal. Anyone can check "
        "a certificate on the verification page using its number (LS-XXXX-XXXX).",
        "",
        "## Courses for individuals",
    ]
    if courses:
        for course in courses:
            lines.extend(_course_lines(course, certificate_courses))
    else:
        lines.append("No courses are open right now.")

    lines += ["", "## Programs for organizations (companies, schools, institutions)",
              "Organizations enroll a group of employees. Priced per employee; no registration fee, placement "
              "test or monthly fee. Steps: 1) choose a program on the organizations page, 2) send the request "
              "form with the number of employees, the contact person and the preferred start date, 3) the team "
              "reviews it and contacts you to agree the details and payment, 4) employees get LearningSpot "
              "accounts, a teacher for each course and a training period."]
    for program in programs:
        lines += [f"### {program.title}",
                  f"- Price per employee: {rwf(program.price_per_employee)}",
                  f"- Request form: {_url('organization_program_enroll', program.id)}"]
        summary = _short(program.overview or program.description)
        if summary:
            lines.append(f"- About: {summary}")
    if not programs:
        lines.append("Programs are arranged on request: use the contact form or call us.")
    return "\n".join(lines)


def public_facts():
    facts = cache.get(PUBLIC_CACHE_KEY)
    if facts is None:
        facts = _build_public_facts()
        cache.set(PUBLIC_CACHE_KEY, facts, PUBLIC_CACHE_SECONDS)
    return facts


# ---------------------------------------------------------------------------
# One student's facts
# ---------------------------------------------------------------------------

def _safe(section):
    """Run one part of the student facts; a problem in one part never breaks the chat."""
    def wrapper(*args, **kwargs):
        try:
            return section(*args, **kwargs)
        except Exception:
            logger.exception("Could not build assistant facts: %s", section.__name__)
            return []
    return wrapper


@_safe
def _profile_lines(user):
    profile = getattr(user, "student_profile", None)
    lines = []
    if profile and profile.proficiency_level:
        lines.append(f"- Level: {profile.get_proficiency_level_display()}")
    if profile and profile.organization_id:
        end = profile.training_end_date
        lines.append("- Training paid by their organization" + (f", until {_date(end)}" if end else ""))
    return lines


@_safe
def _self_paced_lines(user, course):
    from courses.selfpaced import current_access, progress_for
    progress = progress_for(user, course)
    lines = [f"- Lessons done: {progress['done']} of {progress['total']} ({progress['percent']}%)"]
    nxt = progress.get("next_lesson")
    if nxt and progress["done"] < progress["total"]:
        lines.append(f"- Next lesson: {nxt.title} ({_url('lesson_view', course.slug, nxt.id)})")
    access = current_access(user, course)
    if access and access.completed_at:
        lines.append(f"- Finished on {_date(access.completed_at)}; access kept forever")
    elif access and access.expires_at:
        days = (access.expires_at - timezone.now()).days
        lines.append(f"- Must finish by {_date(access.expires_at)} ({max(days, 0)} days left)" if days >= 0
                     else f"- Time to finish ended on {_date(access.expires_at)}; renew on the course page")
    lines.append(f"- Continue: {_url('course_learn', course.slug)}")
    return lines


@_safe
def _live_lines(user, course):
    from courses.models import Assignment, AssignmentSubmission, CourseProgress
    from quizzes.models import Quiz
    lines = []
    progress = CourseProgress.objects.filter(user=user, course=course).first()
    if progress:
        lines.append(f"- Course progress: {progress.progress_percentage}%")
    now = timezone.now()
    assignments = list(Assignment.objects.filter(course=course, status="published",
                                                 assigned_students__student=user).distinct().order_by("due_date"))
    submitted = dict(AssignmentSubmission.objects.filter(assignment__in=assignments, student=user)
                     .values_list("assignment_id", "status"))
    todo = [a for a in assignments if a.id not in submitted]
    for a in todo[:6]:
        when = timezone.localtime(a.due_date)
        state = "OVERDUE, was due" if a.due_date < now else "due"
        lines.append(f"- Assignment to do: {a.title} ({state} {when:%a %d %b %Y %H:%M})")
    graded = sum(1 for s in submitted.values() if s == "graded")
    waiting = len(submitted) - graded
    if submitted:
        lines.append(f"- Assignments handed in: {len(submitted)} ({graded} marked, {waiting} waiting for the teacher). "
                     "Grades and feedback are on the course page.")
    quizzes = Quiz.objects.filter(course=course, is_active=True, is_placement_test=False)
    done_ids = set(user.quiz_attempts.filter(quiz__in=quizzes, completed=True).values_list("quiz_id", flat=True))
    for quiz in quizzes:
        if quiz.id in done_ids:
            continue
        if quiz.available_until and quiz.available_until < now:
            continue
        until = f", open until {timezone.localtime(quiz.available_until):%a %d %b %H:%M}" if quiz.available_until else ""
        lines.append(f"- Quiz to take: {quiz.title} ({quiz.time_limit} min{until})")
    lines.append(f"- Course page: {_url('student_course_dashboard', course.slug)}")
    return lines


@_safe
def _subscription_lines(user, course):
    from subscriptions.models import MonthlySubscription
    sub = MonthlySubscription.objects.filter(student=user, course=course).first()
    if not sub or not course.charge_monthly_fee:
        return []
    text = f"- Monthly fee: {rwf(sub.monthly_price)}, status {sub.get_status_display().lower()}"
    if sub.next_billing_date and sub.next_billing_date < timezone.localdate():
        text += f", a payment was due on {_date(sub.next_billing_date)} (check the Payments page)"
    elif sub.next_billing_date:
        text += f", next payment due {_date(sub.next_billing_date)}"
    if not sub.has_access():
        text += " (course access paused until payment is confirmed)"
    return [text + f". Pay on {_url('subscriptions:dashboard')}"]


@_safe
def _class_lines(user):
    from events.models import Event
    now = timezone.now()
    events = Event.objects.filter(students=user, end_datetime__gte=now,
                                  start_datetime__lte=now + timedelta(days=14)).order_by("start_datetime")[:5]
    lines = [f"- {e.title}: {timezone.localtime(e.start_datetime):%a %d %b %H:%M}–{timezone.localtime(e.end_datetime):%H:%M}"
             for e in events]
    if lines:
        lines.append(f"- Meeting links are on {_url('view_events')}")
    return lines


@_safe
def _certificate_lines(user):
    from certificates.models import Certificate
    lines = []
    for cert in Certificate.objects.filter(student=user, status__in=["issued", "pending"]):
        state = "issued, download it on" if cert.status == "issued" else "being prepared (waiting for approval), see"
        lines.append(f"- {cert.course_title}: {state} {_url('certificates:mine')}")
    return lines


def student_facts(user):
    from accounts.teaching import student_courses
    today = timezone.localdate()
    lines = [f"Today is {_date(today)}.", "## This student"]
    lines += _profile_lines(user) or ["- (no level set yet)"]
    courses = list(student_courses(user)[:10])
    if not courses:
        lines.append("- Not enrolled in any course yet.")
    for course in courses:
        kind = "self-paced" if course.is_self_paced else "teacher-led"
        lines.append(f"### {course.title} ({kind})")
        lines += _self_paced_lines(user, course) if course.is_self_paced else _live_lines(user, course)
        lines += _subscription_lines(user, course)
    classes = _class_lines(user)
    lines += ["## Upcoming classes (next 14 days)"] + (classes or ["- None scheduled"])
    certs = _certificate_lines(user)
    if certs:
        lines += ["## Certificates"] + certs
    lines += ["## Student portal pages",
              f"- Dashboard: {_url('student_dashboard')}",
              f"- Payments: {_url('subscriptions:dashboard')}",
              f"- My classes: {_url('view_events')}",
              f"- Certificates: {_url('certificates:mine')}",
              f"- Study helper (explanations, practice questions, study plan): {_url('assistant:study')}",
              f"- My profile: {_url('update_profile')}"]
    return "\n".join(lines)


def student_course_names(user):
    from accounts.teaching import student_courses
    return list(student_courses(user)[:20])

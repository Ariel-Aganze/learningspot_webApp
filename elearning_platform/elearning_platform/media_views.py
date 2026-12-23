"""Access-controlled serving of user-uploaded media.

Uploaded files used to be served publicly by ``django.conf.urls.static``, so
anyone with a URL could fetch payment screenshots and student work. Every
media request now goes through ``protected_media``:

* public website images (partner logos) are served to everyone;
* otherwise anonymous users are redirected to login;
* payment proofs: only the uploader and admins;
* student work (submissions, quiz file/voice answers): the student, teachers
  and admins;
* self-paced lesson files: students with access to the course (or anyone for
  free preview lessons), teachers and admins;
* everything else (course materials, question images/audio): any logged-in user.
"""
from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.http import Http404
from django.views.static import serve

PUBLIC_DIRS = ("partners/", "news/")
PAYMENT_DIRS = ("payment_proofs/", "monthly_payments/")
STUDENT_WORK_DIRS = (
    "assignment_submissions/",
    "assignment_question_files/",
    "student_uploads/",
    "voice_recordings/",
)


def _is_admin(user):
    return user.is_staff or user.is_superuser or getattr(user, "user_type", None) == "admin"


def _owner_id(path):
    """Return the user id that owns a private upload, or None if unknown."""
    from accounts.models import PaymentProof
    from courses.models import AssignmentQuestionAnswer, AssignmentSubmission
    from quizzes.models import FileAnswer, VoiceRecording
    from subscriptions.models import MonthlyPayment

    lookups = (
        ("payment_proofs/", PaymentProof, "proof_image", "user_id"),
        ("monthly_payments/", MonthlyPayment, "payment_proof", "subscription__student_id"),
        ("assignment_submissions/", AssignmentSubmission, "submission_file", "student_id"),
        ("assignment_question_files/", AssignmentQuestionAnswer, "file_answer", "submission__student_id"),
        ("student_uploads/", FileAnswer, "file", "student_id"),
        ("voice_recordings/", VoiceRecording, "recording", "student_id"),
    )
    for prefix, model, field, owner in lookups:
        if path.startswith(prefix):
            return (
                model.objects.filter(**{field: path})
                .values_list(owner, flat=True)
                .first()
            )
    return None


def can_access_media(user, path):
    if not user.is_authenticated:
        return False
    if _is_admin(user):
        return True
    if path.startswith(PAYMENT_DIRS):
        return _owner_id(path) == user.pk
    if path.startswith(STUDENT_WORK_DIRS):
        if getattr(user, "user_type", None) == "teacher":
            return True
        return _owner_id(path) == user.pk
    return True


def _lesson_file_allowed(user, path):
    from courses.models import Lesson
    from courses.selfpaced import can_open_lesson

    lesson = Lesson.objects.filter(file=path).select_related("module__course").first()
    return bool(lesson) and can_open_lesson(user, lesson)


def protected_media(request, path):
    if path.startswith("lessons/") and ".." not in path:
        if not _lesson_file_allowed(request.user, path):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            raise Http404("File not found")
        response = serve(request, path, document_root=settings.MEDIA_ROOT)
        response["Cache-Control"] = "private, max-age=3600"
        # PDFs are shown inside the lesson page.
        response["X-Frame-Options"] = "SAMEORIGIN"
        return response
    if path.startswith(PUBLIC_DIRS) and ".." not in path:
        response = serve(request, path, document_root=settings.MEDIA_ROOT)
        response["Cache-Control"] = "public, max-age=86400"
        return response
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if not can_access_media(request.user, path):
        # 404 rather than 403 so we don't confirm the file exists.
        raise Http404("File not found")
    response = serve(request, path, document_root=settings.MEDIA_ROOT)
    response["Cache-Control"] = "private, max-age=3600"
    return response

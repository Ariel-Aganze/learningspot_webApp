"""Prepare a certificate as soon as a student completes a course."""
import logging

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from courses.models import CourseAccess, CourseProgress

logger = logging.getLogger("certificates")


def _prepare_later(student_id, course_id, when):
    def run():
        from accounts.models import User
        from courses.models import Course
        from .services import prepare
        try:
            student = User.objects.filter(id=student_id).first()
            course = Course.objects.filter(id=course_id).first()
            if student and course:
                prepare(student, course, timezone.localtime(when).date())
        except Exception:  # never break the student's page because of a certificate
            logger.exception("Could not prepare a certificate for student %s, course %s", student_id, course_id)
    transaction.on_commit(run)


@receiver(post_save, sender=CourseAccess)
def access_completed(sender, instance, **kwargs):
    if instance.completed_at:
        _prepare_later(instance.student_id, instance.course_id, instance.completed_at)


@receiver(post_save, sender=CourseProgress)
def progress_completed(sender, instance, **kwargs):
    if instance.status == "completed" and instance.completed_at:
        _prepare_later(instance.user_id, instance.course_id, instance.completed_at)

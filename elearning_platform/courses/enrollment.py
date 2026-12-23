"""How a student moves through enrollment, driven by each course's setup.

A course can independently:
  * charge a registration fee (paid with proof, approved by an admin),
  * use a placement test (which sets the student's level),
  * charge a monthly course fee (one price, or a price per level).

Steps:
  1. Register: free registrations are cleared at once; paid ones are cleared
     when an admin approves the payment proof.
  2. Once registration is cleared (`complete_registration`):
       - placement-test courses wait for the test; the subscription is
         created from the result (see quizzes results view);
       - otherwise the subscription is created immediately.
  3. The subscription is active straight away when the course has no
     monthly fee; otherwise it waits for the first monthly payment.
"""
import logging

from django.utils import timezone

logger = logging.getLogger(__name__)

DEFAULT_LEVEL = "beginner"


def registration_cleared(student, course):
    """True once the student no longer owes anything to start the course."""
    from accounts.models import CourseApproval, PaymentProof

    if CourseApproval.objects.filter(
        student=student, course=course, is_placement_test_paid=True
    ).exists():
        return True
    return PaymentProof.objects.filter(
        user=student, course=course, status="approved"
    ).exists()


def register_without_fee(student, course):
    """Enroll a student in a course that has no registration fee.

    Records the enrollment (an approved PaymentProof without an image, which
    is what the dashboards list) and moves the student to the next step.
    """
    from accounts.models import PaymentProof

    proof, created = PaymentProof.objects.get_or_create(
        user=student,
        course=course,
        defaults={"status": "approved", "processed_at": timezone.now()},
    )
    if not created and proof.status != "approved":
        proof.status = "approved"
        proof.processed_at = timezone.now()
        proof.save(update_fields=["status", "processed_at"])
    complete_registration(student, course)
    return proof


def complete_registration(student, course, approved_by=None, amount=None):
    """Registration is cleared: unlock the placement test or the course."""
    from accounts.models import CourseApproval

    approval, _ = CourseApproval.objects.get_or_create(
        student=student,
        course=course,
        defaults={
            "is_placement_test_paid": True,
            "approved_by": approved_by,
            "payment_amount": amount if amount is not None else course.registration_fee,
        },
    )
    if not approval.is_placement_test_paid:
        approval.is_placement_test_paid = True
        approval.approved_by = approved_by or approval.approved_by
        approval.save(update_fields=["is_placement_test_paid", "approved_by"])

    if course.is_self_paced:
        from .selfpaced import grant_access
        grant_access(student, course, granted_by=approved_by)

    if course.has_placement_test:
        # The subscription is created from the placement test result.
        return None
    return start_subscription(student, course)


def start_subscription(student, course, level=None):
    """Create (or update) the student's subscription for the course."""
    from subscriptions.utils import create_subscription_after_placement_test

    if level is None:
        profile = getattr(student, "student_profile", None)
        level = (profile.proficiency_level if profile else None) or DEFAULT_LEVEL
    return create_subscription_after_placement_test(student, course, level)


def next_step(student, course):
    """Where to send the student after registering: (url_name, kwargs, message)."""
    from subscriptions.models import MonthlySubscription

    if course.has_placement_test:
        test = course.get_placement_test()
        if test and not test.attempts.filter(student=student, completed=True).exists():
            return ("take_placement_test", {"course_id": course.id},
                    f"You're registered for {course.title}. Next step: the placement test.")
        if not test:
            return ("student_dashboard", {},
                    f"You're registered for {course.title}. The placement test isn't available yet; "
                    "we'll let you know when it is.")
    subscription = MonthlySubscription.objects.filter(student=student, course=course).first()
    if subscription and not subscription.has_access():
        return ("subscriptions:dashboard", {},
                f"You're registered for {course.title}. Make your first monthly payment to start learning.")
    return ("student_course_dashboard", {"slug": course.slug},
            f"Welcome to {course.title}! You can start learning now.")

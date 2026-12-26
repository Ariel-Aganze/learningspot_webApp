from datetime import timedelta

from django.utils import timezone


def admin_alerts(request):
    """Counts shown in the navbar so admins notice new activity without
    having to check the dashboard."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {}
    if not (user.is_staff or user.is_superuser or getattr(user, "user_type", None) == "admin"):
        return {}

    from accounts.models import OrganizationEnrollment, PaymentProof, User
    from certificates.models import Certificate

    week_ago = timezone.now() - timedelta(days=7)
    pending = PaymentProof.objects.filter(status="pending").count()
    org_requests = OrganizationEnrollment.objects.filter(status="pending").count()
    new_students = User.objects.filter(user_type="student", date_joined__gte=week_ago).count()
    return {
        "admin_alert_pending_enrollments": pending,
        "admin_alert_new_students": new_students,
        "admin_alert_org_requests": org_requests,
        "admin_alert_certificates": Certificate.objects.filter(status=Certificate.PENDING).count(),
        "admin_alert_total": pending + org_requests,
    }

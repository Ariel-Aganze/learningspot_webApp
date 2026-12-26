"""The student portal: sidebar layout for students' private pages.

Students see the public website (top navigation, footer) on public pages,
and the portal (sidebar, no footer) everywhere else. Teachers and admins
keep the current layout until their dashboards are redesigned.
"""
from datetime import timedelta

from django.utils import timezone

# URL names (or namespaces) that belong to the public website.
PUBLIC_URL_NAMES = {
    'home', 'course_list', 'course_detail', 'organization_programs',
    'organization_program_enroll', 'login', 'signup', 'logout',
    'forgot_password', 'password_reset_done', 'password_reset_confirm',
    'password_reset_complete',
}
PUBLIC_NAMESPACES = {'news', 'partners', 'newsletter', 'certificates'}
PUBLIC_NAMESPACE_PAGES = {('news', 'list'), ('news', 'detail'), ('partners', 'list'),
                          ('newsletter', 'subscribe'), ('newsletter', 'unsubscribe'),
                          ('certificates', 'verify'), ('certificates', 'verify_code')}


def portal_role(user):
    """'admin', 'student' or None (teachers keep the old layout for now)."""
    if user.is_staff or user.is_superuser or getattr(user, 'user_type', None) == 'admin':
        return 'admin'
    if getattr(user, 'user_type', None) == 'student':
        return 'student'
    if getattr(user, 'user_type', None) == 'teacher':
        return 'teacher'
    return None


def teacher_portal_alerts(teacher, courses):
    """Teacher notifications: work to grade, classes today, new students."""
    from datetime import timedelta
    from django.urls import reverse
    from courses.models import AssignmentSubmission
    from events.models import Event
    from .models import TeacherAssignment
    from .teaching import students_of
    alerts = []
    to_grade = AssignmentSubmission.objects.filter(
        assignment__course__in=courses, student__in=students_of(teacher), status__in=['submitted', 'late']).count()
    if to_grade:
        alerts.append({'icon': 'bi-journal-check', 'tone': 'warn', 'url': reverse('assignment_list'),
                       'text': f"{to_grade} assignment submission{'s' if to_grade > 1 else ''} to grade"})
    today = timezone.localdate()
    for event in Event.objects.filter(teacher=teacher, start_datetime__date=today, end_datetime__gte=timezone.now()).order_by('start_datetime')[:3]:
        alerts.append({'icon': 'bi-camera-video', 'tone': 'info', 'url': reverse('event_detail', args=[event.id]),
                       'text': f"Class today at {timezone.localtime(event.start_datetime):%H:%M}: {event.title}"})
    new = TeacherAssignment.objects.filter(teacher=teacher, assigned_at__gte=timezone.now() - timedelta(days=7)).values('student_id').distinct().count()
    if new:
        alerts.append({'icon': 'bi-person-plus', 'tone': 'info', 'url': reverse('teacher_dashboard') + '#students',
                       'text': f"{new} student{'s' if new > 1 else ''} assigned to you this week"})
    return alerts


def admin_portal_alerts():
    """Admin notifications: what is waiting for a decision."""
    from django.urls import reverse
    from .models import OrganizationEnrollment, PaymentProof
    from subscriptions.models import MonthlyPayment, MonthlySubscription
    dash = reverse('admin_dashboard')
    alerts = []
    pending = PaymentProof.objects.filter(status='pending').count()
    if pending:
        alerts.append({'icon': 'bi-inbox', 'tone': 'danger', 'url': dash + '#pending',
                       'text': f"New enrollments to review: {pending} registration payment{'s' if pending > 1 else ''}"})
    org = OrganizationEnrollment.objects.filter(status='pending').count()
    if org:
        alerts.append({'icon': 'bi-buildings', 'tone': 'danger', 'url': dash + '#organizations',
                       'text': f"Organization requests: {org} waiting"})
    monthly = MonthlyPayment.objects.filter(status='pending').count()
    if monthly:
        alerts.append({'icon': 'bi-credit-card', 'tone': 'warn', 'url': reverse('subscriptions:verification_queue'),
                       'text': f"{monthly} monthly payment{'s' if monthly > 1 else ''} to verify"})
    grace = MonthlySubscription.objects.filter(status='grace_period').count()
    if grace:
        alerts.append({'icon': 'bi-hourglass-split', 'tone': 'warn', 'url': reverse('subscriptions:subscription_management'),
                       'text': f"{grace} subscription{'s' if grace > 1 else ''} in grace period"})
    from certificates.models import Certificate
    ready = Certificate.objects.filter(status=Certificate.PENDING).count()
    if ready:
        alerts.append({'icon': 'bi-award', 'tone': 'warn', 'url': reverse('certificates:manage'),
                       'text': f"{ready} certificate{'s' if ready > 1 else ''} ready to issue"})
    return alerts


def uses_portal(request):
    user = getattr(request, 'user', None)
    if not (user and user.is_authenticated):
        return False
    if portal_role(user) is None:
        return False
    match = getattr(request, 'resolver_match', None)
    if match is None:
        return False
    if match.namespace in PUBLIC_NAMESPACES:
        # The public pages of these apps; their management pages are private.
        if (match.namespace, match.url_name) in PUBLIC_NAMESPACE_PAGES:
            return False
    elif match.url_name in PUBLIC_URL_NAMES:
        return False
    if match.app_name == 'admin':
        return False
    return True


def portal_alerts(user):
    """Things that need the student's attention: [{'icon', 'tone', 'text', 'url'}]."""
    from django.urls import reverse
    alerts = []
    today = timezone.now().date()

    try:
        from subscriptions.models import MonthlyPayment
        overdue = MonthlyPayment.objects.filter(
            subscription__student=user, status='pending', due_date__lt=today).count()
        if overdue:
            alerts.append({'icon': 'bi-credit-card', 'tone': 'danger',
                           'text': f"{overdue} monthly payment{'s' if overdue > 1 else ''} overdue",
                           'url': reverse('subscriptions:dashboard')})
    except Exception:
        pass

    from .models import PaymentProof
    for proof in PaymentProof.objects.filter(user=user, status='rejected').select_related('course')[:3]:
        alerts.append({'icon': 'bi-x-octagon', 'tone': 'danger',
                       'text': f"Payment for {proof.course.title} was not accepted. Please resubmit.",
                       'url': reverse('course_payment', args=[proof.course_id])})
    pending = PaymentProof.objects.filter(user=user, status='pending').count()
    if pending:
        alerts.append({'icon': 'bi-hourglass-split', 'tone': 'info',
                       'text': f"{pending} payment{'s' if pending > 1 else ''} waiting for confirmation",
                       'url': reverse('student_dashboard')})

    from .models import CoursePeriod
    for period in CoursePeriod.objects.filter(student=user).select_related('course'):
        if period.is_ending_soon():
            alerts.append({'icon': 'bi-calendar-x', 'tone': 'warn',
                           'text': f"{period.course.title}: access ends {period.end_date:%b %d}",
                           'url': reverse('student_course_dashboard', args=[period.course.slug])})

    from courses.models import CourseAccess
    soon = timezone.now() + timedelta(days=7)
    for access in CourseAccess.objects.filter(
            student=user, completed_at__isnull=True,
            expires_at__gt=timezone.now(), expires_at__lte=soon).select_related('course'):
        alerts.append({'icon': 'bi-hourglass-bottom', 'tone': 'warn',
                       'text': f"{access.course.title}: {access.days_left} day{'s' if access.days_left != 1 else ''} left to finish",
                       'url': reverse('course_learn', args=[access.course.slug])})

    from certificates.models import Certificate
    for cert in Certificate.objects.filter(student=user, status=Certificate.ISSUED,
                                           issued_at__gte=timezone.now() - timedelta(days=14))[:3]:
        alerts.append({'icon': 'bi-award', 'tone': 'info',
                       'text': f"Your certificate for {cert.course_title} is ready to download",
                       'url': reverse('certificates:view', args=[cert.pk])})
    return alerts


def student_portal(request):
    """Context processor: portal flag, sidebar courses and alerts."""
    if not uses_portal(request):
        return {}
    user = request.user
    match = request.resolver_match
    if portal_role(user) == 'teacher':
        from .teaching import courses_taught
        courses = list(courses_taught(user))
        return {
            'portal': True,
            'portal_role': 'teacher',
            'portal_url_name': match.url_name if match else '',
            'portal_courses': courses,
            'portal_alerts': teacher_portal_alerts(user, courses),
            'portal_today': timezone.localdate(),
        }
    if portal_role(user) == 'admin':
        return {
            'portal': True,
            'portal_role': 'admin',
            'portal_url_name': match.url_name if match else '',
            'portal_alerts': admin_portal_alerts(),
            'portal_today': timezone.localdate(),
        }
    from .teaching import student_courses
    from django.urls import reverse
    from assistant.gemini import is_configured as ai_ready
    from courses.models import Course
    courses = list(student_courses(user)[:12])
    suggestions = list(Course.objects.filter(is_active=True, is_organization_program=False)
                       .exclude(id__in=[c.id for c in courses]).order_by('-created_at')[:3])
    return {
        'portal': True,
        'portal_role': 'student',
        'portal_suggestions': suggestions,
        'assistant_endpoint': reverse('assistant:chat') if ai_ready() else '',
        'portal_url_name': match.url_name if match else '',
        'portal_path': request.path,
        'portal_courses': courses,
        'portal_alerts': portal_alerts(user),
        'portal_today': timezone.localdate(),
    }

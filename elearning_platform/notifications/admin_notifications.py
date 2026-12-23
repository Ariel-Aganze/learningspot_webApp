from django.utils import timezone  
from django.conf import settings
from django.urls import reverse
from .utils import send_email_notification, render_email_template


def get_admin_emails():
    """Everyone who should receive admin notifications.

    settings.ADMINS (from the ADMIN_EMAILS env var) plus every active admin /
    superuser account that has an email address, so admins are notified
    without any extra configuration.
    """
    from django.contrib.auth import get_user_model
    from django.db.models import Q

    emails = [admin[1] for admin in settings.ADMINS]
    emails += list(
        get_user_model().objects.filter(
            Q(is_superuser=True) | Q(user_type='admin'), is_active=True
        ).exclude(email__isnull=True).exclude(email='').values_list('email', flat=True)
    )
    seen, unique = set(), []
    for email in emails:
        key = email.strip().lower()
        if key and key not in seen:
            seen.add(key)
            unique.append(email.strip())
    return unique


def admin_dashboard_url(anchor=''):
    url = settings.SITE_URL.rstrip('/') + reverse('admin_dashboard')
    return f"{url}#{anchor}" if anchor else url

def new_user_registration_notification(user):
    """
    Notify admin about a new user registration.
    
    Args:
        user (User): The newly registered user object
    """
    context = {
        'user': user,
        'user_type': user.get_user_type_display(),
        'registration_date': user.date_joined,
        'admin_dashboard_url': admin_dashboard_url('students' if user.user_type == 'student' else 'teachers'),
    }
    
    subject, html_message, plain_message = render_email_template('admin_new_user', context)
    
    admin_emails = get_admin_emails()
    for admin_email in admin_emails:
        send_email_notification(
            notification_type='new_user_registration',
            recipient_type='admin',
            recipient_email=admin_email,
            subject=subject,
            message=plain_message,
            html_message=html_message
        )

def payment_approval_notification(payment):
    """
    Notify admin about a new payment proof submission.
    
    Args:
        payment (PaymentProof): The payment proof object
    """
    # Fixed: Get the amount from the course's placement_test_price since PaymentProof doesn't have an amount field
    amount = payment.course.placement_test_price if payment.course.placement_test_price else 0
    
    context = {
        'payment': payment,
        'user': payment.user,
        'course': payment.course,
        'amount': amount,  # Fixed: Use the course price instead of payment.amount
        'admin_dashboard_url': admin_dashboard_url('pending')
    }
    
    subject, html_message, plain_message = render_email_template('admin_payment_approval', context)
    
    admin_emails = get_admin_emails()
    for admin_email in admin_emails:
        send_email_notification(
            notification_type='payment_approval',
            recipient_type='admin',
            recipient_email=admin_email,
            subject=subject,
            message=plain_message,
            html_message=html_message
        )

def organization_registration_notification(organization):
    """
    Notify admin about a new organization registration.
    
    Args:
        organization (Organization): The newly registered organization
    """
    context = {
        'organization': organization,
        'contact_person': organization.contact_person,
        'company_name': organization.name,
        'trainees_count': organization.number_of_students,  # Fixed: Use number_of_students instead of number_of_trainees
        'admin_dashboard_url': admin_dashboard_url()
    }
    
    subject, html_message, plain_message = render_email_template('admin_organization_registration', context)
    
    admin_emails = get_admin_emails()
    for admin_email in admin_emails:
        send_email_notification(
            notification_type='organization_registration',
            recipient_type='admin',
            recipient_email=admin_email,
            subject=subject,
            message=plain_message,
            html_message=html_message
        )

def course_enrollment_notification(user, course):
    """
    Notify admin about a new course enrollment.
    
    Args:
        user (User): The user who enrolled
        course (Course): The course they enrolled in
    """
    context = {
        'user': user,
        'course': course,
        'enrollment_date': timezone.now(),  # Fixed: Use django.utils.timezone.now()
        'admin_dashboard_url': admin_dashboard_url()
    }
    
    subject, html_message, plain_message = render_email_template('admin_course_enrollment', context)
    
    admin_emails = get_admin_emails()
    for admin_email in admin_emails:
        send_email_notification(
            notification_type='course_enrollment',
            recipient_type='admin',
            recipient_email=admin_email,
            subject=subject,
            message=plain_message,
            html_message=html_message
        )

def student_teacher_assignment_notification(student, teacher):
    """
    Notify admin when a teacher is assigned to a student.
    
    Args:
        student (User): The student object
        teacher (User): The teacher object
    """
    context = {
        'student': student,
        'teacher': teacher,
        'assignment_date': timezone.now(),  # Fixed: Use django.utils.timezone.now()
        'admin_dashboard_url': admin_dashboard_url()
    }
    
    subject, html_message, plain_message = render_email_template('admin_teacher_assignment', context)
    
    admin_emails = get_admin_emails()
    for admin_email in admin_emails:
        send_email_notification(
            notification_type='teacher_assignment',
            recipient_type='admin',
            recipient_email=admin_email,
            subject=subject,
            message=plain_message,
            html_message=html_message
        )

def assignment_submission_notification(submission):
    """
    Notify admin about a new assignment submission.
    
    Args:
        submission (AssignmentSubmission): The assignment submission object
    """
    context = {
        'submission': submission,
        'student': submission.student,
        'assignment': submission.assignment,
        'submission_date': submission.submitted_at,
        'admin_dashboard_url': admin_dashboard_url()
    }
    
    subject, html_message, plain_message = render_email_template('admin_assignment_submission', context)
    
    admin_emails = get_admin_emails()
    for admin_email in admin_emails:
        send_email_notification(
            notification_type='assignment_submission',
            recipient_type='admin',
            recipient_email=admin_email,
            subject=subject,
            message=plain_message,
            html_message=html_message
        )

def course_period_update_notification(course_period):
    """
    Notify admin when a course period is created or modified.
    
    Args:
        course_period (CoursePeriod): The course period object
    """
    context = {
        'course_period': course_period,
        'student': course_period.student,
        'course': course_period.course,
        'start_date': course_period.start_date,
        'end_date': course_period.end_date,
        'admin_dashboard_url': admin_dashboard_url()
    }
    
    subject, html_message, plain_message = render_email_template('admin_course_period_update', context)
    
    admin_emails = get_admin_emails()
    for admin_email in admin_emails:
        send_email_notification(
            notification_type='course_period_update',
            recipient_type='admin',
            recipient_email=admin_email,
            subject=subject,
            message=plain_message,
            html_message=html_message
        )

def placement_test_completion_notification(student, quiz_attempt):
    """
    Notify admin when a student completes a placement test.
    
    Args:
        student (User): The student who completed the test
        quiz_attempt (QuizAttempt): The quiz attempt object
    """
    # Get proficiency level and corresponding price
    proficiency_level = student.student_profile.proficiency_level
    course = quiz_attempt.quiz.course
    level_price = 0
    
    level_price = course.get_level_price(proficiency_level) or 0
    
    context = {
        'student': student,
        'quiz_attempt': quiz_attempt,
        'proficiency_level': proficiency_level.title() if proficiency_level else 'Not Determined',
        'course': course,
        'level_price': level_price,
        'admin_dashboard_url': admin_dashboard_url()
    }
    
    subject, html_message, plain_message = render_email_template('admin_placement_test_completion', context)
    
    admin_emails = get_admin_emails()
    for admin_email in admin_emails:
        send_email_notification(
            notification_type='placement_test_completion',
            recipient_type='admin',
            recipient_email=admin_email,
            subject=subject,
            message=plain_message,
            html_message=html_message
        )

def course_level_price_update_notification(course_level):
    """
    Notify admin when course level prices are updated.
    
    Args:
        course_level (CourseLevel): The updated course level object
    """
    context = {
        'course_level': course_level,
        'course': course_level.course,
        'level': course_level.get_level_display(),
        'price': course_level.price,
        'admin_dashboard_url': admin_dashboard_url()
    }
    
    subject, html_message, plain_message = render_email_template('admin_course_level_price_update', context)
    
    admin_emails = get_admin_emails()
    for admin_email in admin_emails:
        send_email_notification(
            notification_type='course_level_price_update',
            recipient_type='admin',
            recipient_email=admin_email,
            subject=subject,
            message=plain_message,
            html_message=html_message
        )

def organization_enrollment_request_notification(enrollment):
    """Notify admins that an organization requested a program for its employees."""
    context = {
        'enrollment': enrollment,
        'course': enrollment.course,
        'admin_dashboard_url': admin_dashboard_url('organizations'),
    }
    subject, html_message, plain_message = render_email_template('admin_organization_enrollment', context)
    for admin_email in get_admin_emails():
        send_email_notification(
            notification_type='organization_registration',
            recipient_type='admin',
            recipient_email=admin_email,
            subject=subject,
            message=plain_message,
            html_message=html_message,
        )

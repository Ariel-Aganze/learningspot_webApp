from datetime import timezone
from django.conf import settings
from .utils import send_email_notification, render_email_template

def student_assignment_notification(student, teacher):
    """
    Notify teacher when a new student is assigned to them.
    
    Args:
        student (User): The student being assigned
        teacher (User): The teacher being assigned to
    """
    # Get student's proficiency level
    proficiency_level = 'Not determined'
    if hasattr(student, 'student_profile') and student.student_profile.proficiency_level:
        proficiency_level = student.student_profile.proficiency_level.title()
    
    # Get student's courses
    courses = []
    if hasattr(student, 'student_profile'):
        course_ids = student.student_profile.get_courses()
        from courses.models import Course
        courses = Course.objects.filter(id__in=course_ids)
    
    context = {
        'student': student,
        'teacher': teacher,
        'proficiency_level': proficiency_level,
        'courses': courses,
        'assignment_date': timezone.now(),
        'teacher_dashboard_url': settings.SITE_URL + '/teacher/dashboard/'
    }
    
    subject, html_message, plain_message = render_email_template('teacher_student_assignment', context)
    
    send_email_notification(
        notification_type='student_assignment',
        recipient_type='teacher',
        recipient_email=teacher.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def assignment_submission_teacher_notification(submission):
    """
    Notify teacher when a student submits an assignment.
    
    Args:
        submission (AssignmentSubmission): The assignment submission object
    """
    # Get the teacher
    teacher = None
    if hasattr(submission.student, 'student_profile') and submission.student.student_profile.assigned_teacher:
        teacher = submission.student.student_profile.assigned_teacher
    else:
        # If no teacher is assigned, don't send notification
        return
    
    context = {
        'submission': submission,
        'student': submission.student,
        'assignment': submission.assignment,
        'submission_date': submission.submitted_at,
        'teacher_dashboard_url': settings.SITE_URL + '/teacher/dashboard/',
        'submission_url': settings.SITE_URL + f'/courses/assignment/{submission.assignment.id}/submissions/'
    }
    
    subject, html_message, plain_message = render_email_template('teacher_assignment_submission', context)
    
    send_email_notification(
        notification_type='assignment_submission_teacher',
        recipient_type='teacher',
        recipient_email=teacher.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def timesheet_response_notification(timesheet):
    """
    Notify teacher when a student responds to a timesheet.
    
    Args:
        timesheet (Timesheet): The timesheet object
    """
    # Get selected time options
    selected_options = timesheet.time_options.filter(is_selected=True)
    
    context = {
        'timesheet': timesheet,
        'student': timesheet.student,
        'teacher': timesheet.teacher,
        'selected_options': selected_options,
        'response_date': timesheet.updated_at,
        'teacher_dashboard_url': settings.SITE_URL + '/teacher/dashboard/',
        'events_url': settings.SITE_URL + '/events/'
    }
    
    subject, html_message, plain_message = render_email_template('teacher_timesheet_response', context)
    
    send_email_notification(
        notification_type='timesheet_response',
        recipient_type='teacher',
        recipient_email=timesheet.teacher.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def event_scheduling_notification(event):
    """
    Notify teacher when an event is scheduled.
    
    Args:
        event (Event): The event object
    """
    context = {
        'event': event,
        'teacher': event.teacher,
        'students': event.students.all(),
        'start_datetime': event.start_datetime,
        'end_datetime': event.end_datetime,
        'meeting_link': event.meeting_link,
        'teacher_dashboard_url': settings.SITE_URL + '/teacher/dashboard/',
        'event_url': settings.SITE_URL + f'/event/{event.id}/'
    }
    
    subject, html_message, plain_message = render_email_template('teacher_event_scheduling', context)
    
    send_email_notification(
        notification_type='event_scheduling',
        recipient_type='teacher',
        recipient_email=event.teacher.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def quiz_completion_notification(quiz_attempt):
    """
    Notify teacher when a student completes a quiz.
    
    Args:
        quiz_attempt (QuizAttempt): The quiz attempt object
    """
    # Get the teacher
    teacher = None
    if hasattr(quiz_attempt.student, 'student_profile') and quiz_attempt.student.student_profile.assigned_teacher:
        teacher = quiz_attempt.student.student_profile.assigned_teacher
    else:
        # If no teacher is assigned, don't send notification
        return
    
    context = {
        'quiz_attempt': quiz_attempt,
        'student': quiz_attempt.student,
        'quiz': quiz_attempt.quiz,
        'score': quiz_attempt.score,
        'completion_date': quiz_attempt.completed_at,
        'teacher_dashboard_url': settings.SITE_URL + '/teacher/dashboard/',
        'quiz_url': settings.SITE_URL + f'/quizzes/quiz/{quiz_attempt.quiz.id}/'
    }
    
    subject, html_message, plain_message = render_email_template('teacher_quiz_completion', context)
    
    send_email_notification(
        notification_type='quiz_completion',
        recipient_type='teacher',
        recipient_email=teacher.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def course_period_update_teacher_notification(course_period):
    """
    Notify teacher when a student's course period is updated.
    
    Args:
        course_period (CoursePeriod): The course period object
    """
    # Get the teacher
    teacher = None
    if hasattr(course_period.student, 'student_profile') and course_period.student.student_profile.assigned_teacher:
        teacher = course_period.student.student_profile.assigned_teacher
    else:
        # If no teacher is assigned, don't send notification
        return
    
    context = {
        'course_period': course_period,
        'student': course_period.student,
        'course': course_period.course,
        'start_date': course_period.start_date,
        'end_date': course_period.end_date,
        'teacher_dashboard_url': settings.SITE_URL + '/teacher/dashboard/'
    }
    
    subject, html_message, plain_message = render_email_template('teacher_course_period_update', context)
    
    send_email_notification(
        notification_type='course_period_update_teacher',
        recipient_type='teacher',
        recipient_email=teacher.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def payment_approval_teacher_notification(payment):
    """
    Notify teacher when a student's payment is approved.
    
    Args:
        payment (PaymentProof): The payment proof object
    """
    # Get the teacher
    teacher = None
    if hasattr(payment.user, 'student_profile') and payment.user.student_profile.assigned_teacher:
        teacher = payment.user.student_profile.assigned_teacher
    else:
        # If no teacher is assigned, don't send notification
        return
    
    context = {
        'payment': payment,
        'student': payment.user,
        'course': payment.course,
        'approval_date': payment.processed_at,
        'teacher_dashboard_url': settings.SITE_URL + '/teacher/dashboard/'
    }
    
    subject, html_message, plain_message = render_email_template('teacher_payment_approval', context)
    
    send_email_notification(
        notification_type='payment_approval_teacher',
        recipient_type='teacher',
        recipient_email=teacher.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def placement_test_results_teacher_notification(student, quiz_attempt):
    """
    Notify teacher when a student completes a placement test.
    
    Args:
        student (User): The student who completed the test
        quiz_attempt (QuizAttempt): The quiz attempt object
    """
    # Get the teacher
    teacher = None
    if hasattr(student, 'student_profile') and student.student_profile.assigned_teacher:
        teacher = student.student_profile.assigned_teacher
    else:
        # If no teacher is assigned, don't send notification
        return
    
    # Get proficiency level and corresponding price
    proficiency_level = student.student_profile.proficiency_level
    course = quiz_attempt.quiz.course
    level_price = 0
    
    try:
        course_level = course.levels.get(level=proficiency_level)
        level_price = course_level.price
    except:
        pass
    
    context = {
        'student': student,
        'teacher': teacher,
        'quiz_attempt': quiz_attempt,
        'proficiency_level': proficiency_level.title() if proficiency_level else 'Not Determined',
        'course': course,
        'level_price': level_price,
        'teacher_dashboard_url': settings.SITE_URL + '/teacher/dashboard/',
        'quiz_url': settings.SITE_URL + f'/quizzes/quiz/{quiz_attempt.quiz.id}/'
    }
    
    subject, html_message, plain_message = render_email_template('teacher_placement_test_results', context)
    
    send_email_notification(
        notification_type='placement_test_results_teacher',
        recipient_type='teacher',
        recipient_email=teacher.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

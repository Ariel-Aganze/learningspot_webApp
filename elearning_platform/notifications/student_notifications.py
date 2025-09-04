from datetime import timezone
from django.conf import settings
from .utils import send_email_notification, render_email_template

def registration_confirmation_notification(user):
    """
    Notify student when their account is created.
    
    Args:
        user (User): The newly registered user
    """
    context = {
        'user': user,
        'login_url': settings.SITE_URL + '/accounts/login/',
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'courses_url': settings.SITE_URL + '/courses/'
    }
    
    subject, html_message, plain_message = render_email_template('student_registration_confirmation', context)
    
    send_email_notification(
        notification_type='registration_confirmation',
        recipient_type='student',
        recipient_email=user.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def teacher_assignment_student_notification(student, teacher):
    """
    Notify student when a teacher is assigned to them.
    
    Args:
        student (User): The student being assigned
        teacher (User): The teacher being assigned to
    """
    context = {
        'student': student,
        'teacher': teacher,
        'teacher_email': teacher.email,
        'teacher_phone': teacher.phone_number if hasattr(teacher, 'phone_number') else 'Not provided',
        'dashboard_url': settings.SITE_URL + '/student/dashboard/'
    }
    
    subject, html_message, plain_message = render_email_template('student_teacher_assignment', context)
    
    send_email_notification(
        notification_type='teacher_assignment_student',
        recipient_type='student',
        recipient_email=student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def payment_status_notification(payment):
    """
    Notify student when their payment status changes.
    
    Args:
        payment (PaymentProof): The payment proof object
    """
    context = {
        'payment': payment,
        'user': payment.user,
        'course': payment.course,
        'status': payment.get_status_display(),
        'processed_at': payment.processed_at,
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'course_url': settings.SITE_URL + f'/courses/{payment.course.slug}/'
    }
    
    subject, html_message, plain_message = render_email_template('student_payment_status', context)
    
    send_email_notification(
        notification_type='payment_status',
        recipient_type='student',
        recipient_email=payment.user.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def new_assignment_notification(assignment, student):
    """
    Notify student when a new assignment is created.
    
    Args:
        assignment (Assignment): The assignment object
        student (User): The student to notify
    """
    context = {
        'assignment': assignment,
        'student': student,
        'course': assignment.course,
        'due_date': assignment.due_date,
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'assignment_url': settings.SITE_URL + f'/courses/assignment/{assignment.id}/'
    }
    
    subject, html_message, plain_message = render_email_template('student_new_assignment', context)
    
    send_email_notification(
        notification_type='new_assignment',
        recipient_type='student',
        recipient_email=student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def assignment_graded_notification(submission):
    """
    Notify student when their assignment is graded.
    
    Args:
        submission (AssignmentSubmission): The assignment submission object
    """
    context = {
        'submission': submission,
        'student': submission.student,
        'assignment': submission.assignment,
        'grade': submission.grade,
        'feedback': submission.feedback,
        'graded_at': submission.graded_at,
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'assignment_url': settings.SITE_URL + f'/courses/assignment/{submission.assignment.id}/'
    }
    
    subject, html_message, plain_message = render_email_template('student_assignment_graded', context)
    
    send_email_notification(
        notification_type='assignment_graded',
        recipient_type='student',
        recipient_email=submission.student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def timesheet_request_notification(timesheet):
    """
    Notify student when a teacher sends a timesheet request.
    
    Args:
        timesheet (Timesheet): The timesheet object
    """
    context = {
        'timesheet': timesheet,
        'student': timesheet.student,
        'teacher': timesheet.teacher,
        'time_options': timesheet.time_options.all(),
        'created_at': timesheet.created_at,
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'timesheet_url': settings.SITE_URL + f'/events/timesheet/select/{timesheet.id}/'
    }
    
    subject, html_message, plain_message = render_email_template('student_timesheet_request', context)
    
    send_email_notification(
        notification_type='timesheet_request',
        recipient_type='student',
        recipient_email=timesheet.student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def event_scheduled_notification(event, student):
    """
    Notify student when an event is scheduled.
    
    Args:
        event (Event): The event object
        student (User): The student to notify
    """
    context = {
        'event': event,
        'student': student,
        'teacher': event.teacher,
        'start_datetime': event.start_datetime,
        'end_datetime': event.end_datetime,
        'meeting_link': event.meeting_link,
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'event_url': settings.SITE_URL + f'/event/{event.id}/'
    }
    
    subject, html_message, plain_message = render_email_template('student_event_scheduled', context)
    
    send_email_notification(
        notification_type='event_scheduled',
        recipient_type='student',
        recipient_email=student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def new_course_material_notification(material, student):
    """
    Notify student when new course material is added.
    
    Args:
        material (CourseMaterial): The course material object
        student (User): The student to notify
    """
    context = {
        'material': material,
        'student': student,
        'course': material.course,
        'title': material.title,
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'material_url': settings.SITE_URL + f'/courses/material/{material.id}/'
    }
    
    subject, html_message, plain_message = render_email_template('student_new_course_material', context)
    
    send_email_notification(
        notification_type='new_course_material',
        recipient_type='student',
        recipient_email=student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def quiz_results_notification(quiz_attempt):
    """
    Notify student when their quiz results are available.
    
    Args:
        quiz_attempt (QuizAttempt): The quiz attempt object
    """
    context = {
        'quiz_attempt': quiz_attempt,
        'student': quiz_attempt.student,
        'quiz': quiz_attempt.quiz,
        'score': quiz_attempt.score,
        'completion_date': quiz_attempt.completed_at,
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'quiz_url': settings.SITE_URL + f'/quizzes/results/{quiz_attempt.id}/'
    }
    
    subject, html_message, plain_message = render_email_template('student_quiz_results', context)
    
    send_email_notification(
        notification_type='quiz_results',
        recipient_type='student',
        recipient_email=quiz_attempt.student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def course_period_reminder_notification(course_period):
    """
    Notify student when their course period is about to expire.
    
    Args:
        course_period (CoursePeriod): The course period object
    """
    context = {
        'course_period': course_period,
        'student': course_period.student,
        'course': course_period.course,
        'end_date': course_period.end_date,
        'days_remaining': (course_period.end_date - timezone.now().date()).days,
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'course_url': settings.SITE_URL + f'/courses/{course_period.course.slug}/'
    }
    
    subject, html_message, plain_message = render_email_template('student_course_period_reminder', context)
    
    send_email_notification(
        notification_type='course_period_reminder',
        recipient_type='student',
        recipient_email=course_period.student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def placement_test_payment_notification(student, course):
    """
    Notify student when they need to make a placement test payment.
    
    Args:
        student (User): The student to notify
        course (Course): The course object
    """
    context = {
        'student': student,
        'course': course,
        'placement_test_price': course.placement_test_price,
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'payment_url': settings.SITE_URL + f'/courses/{course.slug}/payment/'
    }
    
    subject, html_message, plain_message = render_email_template('student_placement_test_payment', context)
    
    send_email_notification(
        notification_type='placement_test_payment',
        recipient_type='student',
        recipient_email=student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def placement_test_results_notification(student, quiz_attempt):
    """
    Notify student when their placement test results are available.
    
    Args:
        student (User): The student who completed the test
        quiz_attempt (QuizAttempt): The quiz attempt object
    """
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
        'quiz_attempt': quiz_attempt,
        'proficiency_level': proficiency_level.title() if proficiency_level else 'Not Determined',
        'course': course,
        'level_price': level_price,
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'quiz_url': settings.SITE_URL + f'/quizzes/results/{quiz_attempt.id}/'
    }
    
    subject, html_message, plain_message = render_email_template('student_placement_test_results', context)
    
    send_email_notification(
        notification_type='placement_test_results',
        recipient_type='student',
        recipient_email=student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def subscription_payment_reminder_notification(student):
    """
    Notify student when their monthly subscription payment is due.
    
    Args:
        student (User): The student to notify
    """
    # Get proficiency level and corresponding price
    proficiency_level = student.student_profile.proficiency_level
    level_price = 0
    course = None
    
    # Get student's active courses
    if hasattr(student, 'student_profile'):
        course_ids = student.student_profile.get_courses()
        from courses.models import Course, CourseLevel
        courses = Course.objects.filter(id__in=course_ids)
        
        if courses.exists():
            course = courses.first()  # Get the first course for price info
            try:
                course_level = CourseLevel.objects.get(course=course, level=proficiency_level)
                level_price = course_level.price
            except:
                pass
    
    context = {
        'student': student,
        'proficiency_level': proficiency_level.title() if proficiency_level else 'Not Determined',
        'course': course,
        'level_price': level_price,
        'due_date': timezone.now().date() + timezone.timedelta(days=7),  # Due in 7 days
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'payment_url': settings.SITE_URL + '/courses/subscription/payment/'
    }
    
    subject, html_message, plain_message = render_email_template('student_subscription_payment_reminder', context)
    
    send_email_notification(
        notification_type='subscription_payment_reminder',
        recipient_type='student',
        recipient_email=student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def level_advancement_notification(student, old_level, new_level):
    """
    Notify student when they advance to a higher proficiency level.
    
    Args:
        student (User): The student who advanced
        old_level (str): The previous proficiency level
        new_level (str): The new proficiency level
    """
    # Get course and new level price
    course = None
    level_price = 0
    
    # Get student's active courses
    if hasattr(student, 'student_profile'):
        course_ids = student.student_profile.get_courses()
        from courses.models import Course, CourseLevel
        courses = Course.objects.filter(id__in=course_ids)
        
        if courses.exists():
            course = courses.first()  # Get the first course for price info
            try:
                course_level = CourseLevel.objects.get(course=course, level=new_level)
                level_price = course_level.price
            except:
                pass
    
    context = {
        'student': student,
        'old_level': old_level.title() if old_level else 'Not Determined',
        'new_level': new_level.title() if new_level else 'Not Determined',
        'course': course,
        'level_price': level_price,
        'dashboard_url': settings.SITE_URL + '/student/dashboard/'
    }
    
    subject, html_message, plain_message = render_email_template('student_level_advancement', context)
    
    send_email_notification(
        notification_type='level_advancement',
        recipient_type='student',
        recipient_email=student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

def new_quiz_notification(quiz, student):
    """
    Notify student when a new quiz is created.
    
    Args:
        quiz (Quiz): The quiz object
        student (User): The student to notify
    """
    context = {
        'quiz': quiz,
        'student': student,
        'course': quiz.course,
        'time_limit': quiz.time_limit,
        'passing_score': quiz.passing_score,
        'max_points': quiz.max_points,
        'dashboard_url': settings.SITE_URL + '/student/dashboard/',
        'quiz_url': settings.SITE_URL + f'/quizzes/{quiz.id}/start/'
    }
    
    subject, html_message, plain_message = render_email_template('student_new_quiz', context)
    
    send_email_notification(
        notification_type='new_quiz',
        recipient_type='student',
        recipient_email=student.email,
        subject=subject,
        message=plain_message,
        html_message=html_message
    )

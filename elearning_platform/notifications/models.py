from django.db import models
from django.conf import settings
from django.utils import timezone

class EmailNotification(models.Model):
    """
    Model to store email notification history
    """
    RECIPIENT_TYPES = (
        ('admin', 'Admin'),
        ('teacher', 'Teacher'),
        ('student', 'Student'),
    )
    
    NOTIFICATION_TYPES = (
        # Admin notifications
        ('new_user_registration', 'New User Registration'),
        ('payment_approval', 'Payment Approval'),
        ('organization_registration', 'Organization Registration'),
        ('course_enrollment', 'Course Enrollment'),
        ('teacher_assignment', 'Teacher Assignment'),
        ('assignment_submission', 'Assignment Submission'),
        ('course_period_update', 'Course Period Update'),
        ('system_event', 'System Event'),
        ('placement_test_completion', 'Placement Test Completion'),
        ('course_level_price_update', 'Course Level Price Update'),
        
        # Teacher notifications
        ('student_assignment', 'Student Assignment to Teacher'),
        ('assignment_submission_teacher', 'Assignment Submission to Teacher'),
        ('timesheet_response', 'Timesheet Response'),
        ('event_scheduling', 'Event Scheduling'),
        ('quiz_completion', 'Quiz Completion'),
        ('course_period_update_teacher', 'Course Period Update for Teacher'),
        ('payment_approval_teacher', 'Payment Approval for Teacher'),
        ('placement_test_results_teacher', 'Placement Test Results for Teacher'),
        
        # Student notifications
        ('registration_confirmation', 'Registration Confirmation'),
        ('teacher_assignment_student', 'Teacher Assignment to Student'),
        ('payment_status', 'Payment Status'),
        ('new_assignment', 'New Assignment'),
        ('assignment_graded', 'Assignment Graded'),
        ('timesheet_request', 'Timesheet Request'),
        ('event_scheduled', 'Event Scheduled'),
        ('new_course_material', 'New Course Material'),
        ('quiz_results', 'Quiz Results'),
        ('course_period_reminder', 'Course Period Reminder'),
        ('placement_test_payment', 'Placement Test Payment'),
        ('placement_test_results', 'Placement Test Results'),
        ('subscription_payment_reminder', 'Subscription Payment Reminder'),
        ('level_advancement', 'Level Advancement'),
        ('new_quiz', 'New Quiz'),
    )
    
    recipient_type = models.CharField(max_length=10, choices=RECIPIENT_TYPES)
    notification_type = models.CharField(max_length=50, choices=NOTIFICATION_TYPES)
    recipient_email = models.EmailField()
    subject = models.CharField(max_length=255)
    message = models.TextField()
    sent_at = models.DateTimeField(default=timezone.now)
    is_sent = models.BooleanField(default=False)
    error_message = models.TextField(blank=True, null=True)
    
    class Meta:
        ordering = ['-sent_at']
        indexes = [
            models.Index(fields=['recipient_type']),
            models.Index(fields=['notification_type']),
            models.Index(fields=['is_sent']),
        ]
    
    def __str__(self):
        return f"{self.get_notification_type_display()} to {self.recipient_email}"
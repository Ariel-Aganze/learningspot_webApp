from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta
from accounts.models import CoursePeriod, StudentProfile, PaymentProof
from notifications.student_notifications import course_period_reminder_notification, subscription_payment_reminder_notification

class Command(BaseCommand):
    help = 'Send scheduled notification reminders'

    def handle(self, *args, **options):
        self.stdout.write("Starting scheduled notifications...")
        
        # Course period expiry reminders - for periods ending in 3 days
        expiry_date = timezone.now().date() + timedelta(days=3)
        expiring_periods = CoursePeriod.objects.filter(end_date=expiry_date)
        
        self.stdout.write(f"Found {expiring_periods.count()} course periods expiring on {expiry_date}")
        
        for period in expiring_periods:
            course_period_reminder_notification(period)
            self.stdout.write(self.style.SUCCESS(f"Sent course period reminder to {period.student.email}"))
        
        # Monthly subscription payment reminders - for active students with a proficiency level
        students = StudentProfile.objects.filter(proficiency_level__isnull=False)
        
        self.stdout.write(f"Found {students.count()} students with proficiency levels")
        
        for student_profile in students:
            # Check if student has active enrollments
            active_enrollments = PaymentProof.objects.filter(
                user=student_profile.user,
                status='approved'
            ).exists()
            
            if active_enrollments:
                subscription_payment_reminder_notification(student_profile.user)
                self.stdout.write(self.style.SUCCESS(
                    f"Sent subscription payment reminder to {student_profile.user.email}"
                ))
        
        self.stdout.write(self.style.SUCCESS("Completed sending scheduled notifications"))
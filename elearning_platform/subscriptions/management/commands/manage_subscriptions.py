from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta
from subscriptions.models import MonthlySubscription, MonthlyPayment, PaymentReminder, SubscriptionSettings
from subscriptions.utils import check_overdue_subscriptions
from subscriptions.notifications import (
    send_payment_reminder,
    send_overdue_notice,
    send_grace_period_notice,
    send_suspension_notice
)

class Command(BaseCommand):
    help = 'Manage monthly subscriptions: check overdue payments, send reminders, handle suspensions'

    def add_arguments(self, parser):
        parser.add_argument(
            '--check-overdue',
            action='store_true',
            help='Check for overdue payments and update subscription status',
        )
        parser.add_argument(
            '--send-reminders',
            action='store_true',
            help='Send payment reminders',
        )
        parser.add_argument(
            '--suspend-overdue',
            action='store_true',
            help='Suspend subscriptions that exceeded grace period',
        )
        parser.add_argument(
            '--all',
            action='store_true',
            help='Run all subscription management tasks',
        )

    def handle(self, *args, **options):
        if options['all']:
            options['check_overdue'] = True
            options['send_reminders'] = True
            options['suspend_overdue'] = True

        if options['check_overdue']:
            self.check_overdue_payments()
        
        if options['send_reminders']:
            self.send_payment_reminders()
            
        if options['suspend_overdue']:
            self.suspend_overdue_subscriptions()

    def check_overdue_payments(self):
        """Check for overdue payments and start grace periods"""
        self.stdout.write("Checking for overdue payments...")
        
        today = timezone.now().date()
        
        # Find subscriptions with overdue payments
        overdue_subscriptions = MonthlySubscription.objects.filter(
            next_billing_date__lt=today,
            status='pending_payment'
        )
        
        grace_periods_started = 0
        for subscription in overdue_subscriptions:
            try:
                subscription.start_grace_period()
                grace_periods_started += 1
                
                # Send grace period notice
                send_grace_period_notice(subscription)
                
                self.stdout.write(
                    self.style.WARNING(
                        f"Started grace period for {subscription.student.username} - {subscription.course.title}"
                    )
                )
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f"Error starting grace period for {subscription}: {str(e)}")
                )
        
        self.stdout.write(
            self.style.SUCCESS(f"Started grace period for {grace_periods_started} subscriptions")
        )

    def send_payment_reminders(self):
        """Send various payment reminders based on due dates"""
        self.stdout.write("Sending payment reminders...")
        
        today = timezone.now().date()
        settings = SubscriptionSettings.get_settings()
        
        # 1. Upcoming payment reminders (3 days before due)
        upcoming_date = today + timedelta(days=settings.reminder_days_before)
        upcoming_subscriptions = MonthlySubscription.objects.filter(
            next_billing_date=upcoming_date,
            status='active'
        )
        
        for subscription in upcoming_subscriptions:
            if not self.reminder_already_sent(subscription, 'upcoming'):
                send_payment_reminder(subscription, 'upcoming')
                self.create_reminder_record(subscription, 'upcoming')
                self.stdout.write(f"Sent upcoming payment reminder to {subscription.student.username}")
        
        # 2. Due today reminders
        due_today_subscriptions = MonthlySubscription.objects.filter(
            next_billing_date=today,
            status__in=['active', 'pending_payment']
        )
        
        for subscription in due_today_subscriptions:
            if not self.reminder_already_sent(subscription, 'due_today'):
                send_payment_reminder(subscription, 'due_today')
                self.create_reminder_record(subscription, 'due_today')
                self.stdout.write(f"Sent due today reminder to {subscription.student.username}")
        
        # 3. First overdue notice (1 day after due)
        first_overdue_date = today - timedelta(days=settings.first_overdue_reminder_days)
        first_overdue_subscriptions = MonthlySubscription.objects.filter(
            next_billing_date=first_overdue_date,
            status__in=['pending_payment', 'grace_period']
        )
        
        for subscription in first_overdue_subscriptions:
            if not self.reminder_already_sent(subscription, 'overdue_1'):
                send_overdue_notice(subscription, days_overdue=1)
                self.create_reminder_record(subscription, 'overdue_1')
                self.stdout.write(f"Sent first overdue notice to {subscription.student.username}")
        
        # 4. Final notice (5 days after due)
        final_notice_date = today - timedelta(days=settings.final_notice_days)
        final_notice_subscriptions = MonthlySubscription.objects.filter(
            next_billing_date=final_notice_date,
            status='grace_period'
        )
        
        for subscription in final_notice_subscriptions:
            if not self.reminder_already_sent(subscription, 'overdue_5'):
                send_overdue_notice(subscription, days_overdue=5, is_final=True)
                self.create_reminder_record(subscription, 'overdue_5')
                self.stdout.write(f"Sent final notice to {subscription.student.username}")

    def suspend_overdue_subscriptions(self):
        """Suspend subscriptions that have exceeded grace period"""
        self.stdout.write("Checking for subscriptions to suspend...")
        
        suspensions = 0
        grace_period_subscriptions = MonthlySubscription.objects.filter(
            status='grace_period'
        )
        
        for subscription in grace_period_subscriptions:
            if subscription.should_be_suspended():
                try:
                    subscription.suspend_subscription()
                    suspensions += 1
                    
                    # Send suspension notice
                    send_suspension_notice(subscription)
                    self.create_reminder_record(subscription, 'suspended')
                    
                    self.stdout.write(
                        self.style.ERROR(
                            f"Suspended {subscription.student.username} - {subscription.course.title}"
                        )
                    )
                except Exception as e:
                    self.stdout.write(
                        self.style.ERROR(f"Error suspending {subscription}: {str(e)}")
                    )
        
        self.stdout.write(
            self.style.SUCCESS(f"Suspended {suspensions} subscriptions")
        )

    def reminder_already_sent(self, subscription, reminder_type):
        """Check if reminder was already sent today"""
        today = timezone.now().date()
        return PaymentReminder.objects.filter(
            subscription=subscription,
            reminder_type=reminder_type,
            sent_at__date=today
        ).exists()

    def create_reminder_record(self, subscription, reminder_type):
        """Create a record of sent reminder"""
        PaymentReminder.objects.create(
            subscription=subscription,
            reminder_type=reminder_type,
            email_sent=True,
            email_sent_at=timezone.now(),
            subject=f"Payment reminder - {reminder_type}",
            message=f"Sent {reminder_type} reminder for {subscription.course.title}"
        )



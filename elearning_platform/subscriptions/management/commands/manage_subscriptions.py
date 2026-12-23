from django.core.management.base import BaseCommand
from django.utils import timezone
from subscriptions.utils import check_overdue_subscriptions, send_payment_reminder
from subscriptions.models import MonthlySubscription, SubscriptionSettings

class Command(BaseCommand):
    help = 'Manage subscription tasks: check overdue, send reminders'

    def add_arguments(self, parser):
        parser.add_argument(
            '--check-overdue',
            action='store_true',
            help='Check and update overdue subscriptions',
        )
        parser.add_argument(
            '--send-reminders',
            action='store_true',
            help='Send payment reminders to students',
        )
        parser.add_argument(
            '--all',
            action='store_true',
            help='Run all subscription maintenance tasks',
        )

    def handle(self, *args, **options):
        if options['all'] or options['check_overdue']:
            self.stdout.write('Checking overdue subscriptions...')
            updated_count = check_overdue_subscriptions()
            self.stdout.write(
                self.style.SUCCESS(f'Updated {updated_count} subscription statuses')
            )

        if options['all'] or options['send_reminders']:
            self.stdout.write('Sending payment reminders...')
            try:
                reminder_count = self.send_payment_reminders()
                self.stdout.write(
                    self.style.SUCCESS(f'Sent {reminder_count} payment reminders')
                )
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f'Error sending reminders: {e}')
                )

        if not any([options['all'], options['check_overdue'], options['send_reminders']]):
            # Default: just check overdue
            updated_count = check_overdue_subscriptions()
            self.stdout.write(
                self.style.SUCCESS(f'Updated {updated_count} subscription statuses')
            )

        # Show summary
        self.show_summary()

    def send_payment_reminders(self):
        """Send payment reminders based on settings"""
        today = timezone.now().date()
        settings = SubscriptionSettings.get_settings()
        reminder_count = 0
        
        # Send reminders before due date (only to paying students)
        reminder_date = today + timezone.timedelta(days=settings.reminder_days_before)
        subscriptions_due_soon = MonthlySubscription.objects.filter(
            next_billing_date=reminder_date,
            status__in=['active', 'pending_payment'],
            is_organization_student=False,
            course__charge_monthly_fee=True,
        )
        
        for subscription in subscriptions_due_soon:
            if send_payment_reminder(subscription, 'before_due'):
                reminder_count += 1
        
        # Send overdue reminders
        overdue_date = today - timezone.timedelta(days=settings.first_overdue_reminder_days)
        overdue_subscriptions = MonthlySubscription.objects.filter(
            next_billing_date=overdue_date,
            status__in=['pending_payment', 'grace_period'],
            is_organization_student=False,
            course__charge_monthly_fee=True,
        )
        
        for subscription in overdue_subscriptions:
            if send_payment_reminder(subscription, 'overdue'):
                reminder_count += 1
        
        # Send final notices
        final_notice_date = today - timezone.timedelta(days=settings.final_notice_days)
        final_notice_subscriptions = MonthlySubscription.objects.filter(
            next_billing_date=final_notice_date,
            status='grace_period',
            is_organization_student=False,
            course__charge_monthly_fee=True,
        )
        
        for subscription in final_notice_subscriptions:
            if send_payment_reminder(subscription, 'final_notice'):
                reminder_count += 1
        
        return reminder_count

    def show_summary(self):
        """Show subscription statistics summary"""
        stats = {
            'total': MonthlySubscription.objects.count(),
            'active': MonthlySubscription.objects.filter(status='active').count(),
            'pending': MonthlySubscription.objects.filter(status='pending_payment').count(),
            'grace': MonthlySubscription.objects.filter(status='grace_period').count(),
            'suspended': MonthlySubscription.objects.filter(status='suspended').count(),
            'organization': MonthlySubscription.objects.filter(is_organization_student=True).count(),
            'paying': MonthlySubscription.objects.filter(is_organization_student=False).count(),
        }

        self.stdout.write('\n--- Subscription Summary ---')
        self.stdout.write(f'Total Subscriptions: {stats["total"]}')
        self.stdout.write(f'Organization Students: {stats["organization"]} (free access)')
        self.stdout.write(f'Paying Students: {stats["paying"]}')
        self.stdout.write(f'Active: {stats["active"]}')
        self.stdout.write(f'Pending Payment: {stats["pending"]}')
        self.stdout.write(f'Grace Period: {stats["grace"]}')
        self.stdout.write(f'Suspended: {stats["suspended"]}')
        self.stdout.write('--- End Summary ---\n')
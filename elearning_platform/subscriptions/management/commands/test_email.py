# Create this file: subscriptions/management/commands/test_email.py

from django.core.management.base import BaseCommand
from subscriptions.notifications import test_email_configuration
from subscriptions.models import MonthlySubscription

class Command(BaseCommand):
    help = 'Test email configuration and send sample reminder'

    def add_arguments(self, parser):
        parser.add_argument(
            '--test-reminder',
            action='store_true',
            help='Send a test reminder to the first available subscription',
        )

    def handle(self, *args, **options):
        self.stdout.write('Testing email configuration...\n')
        
        # Test basic email configuration
        if test_email_configuration():
            self.stdout.write(
                self.style.SUCCESS('✅ Basic email configuration test passed!')
            )
        else:
            self.stdout.write(
                self.style.ERROR('❌ Basic email configuration test failed!')
            )
            return
        
        # Test payment reminder if requested
        if options['test_reminder']:
            self.stdout.write('\nTesting payment reminder email...')
            
            # Find a non-organization subscription to test with
            test_subscription = MonthlySubscription.objects.filter(
                is_organization_student=False
            ).first()
            
            if test_subscription:
                from subscriptions.notifications import send_payment_reminder
                
                self.stdout.write(f'Sending test reminder to: {test_subscription.student.email}')
                
                if send_payment_reminder(test_subscription, 'due_today'):
                    self.stdout.write(
                        self.style.SUCCESS('✅ Test reminder sent successfully!')
                    )
                else:
                    self.stdout.write(
                        self.style.ERROR('❌ Test reminder failed!')
                    )
            else:
                self.stdout.write(
                    self.style.WARNING('⚠️  No non-organization subscriptions found for testing')
                )
        
        self.stdout.write('\nTest completed!')
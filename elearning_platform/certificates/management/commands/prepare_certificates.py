from django.core.management.base import BaseCommand

from certificates.services import scan


class Command(BaseCommand):
    help = "Prepare certificates for students who completed a course (admins still issue them)."

    def handle(self, *args, **options):
        created = scan()
        self.stdout.write(self.style.SUCCESS(f"{created} certificate(s) ready to issue."))

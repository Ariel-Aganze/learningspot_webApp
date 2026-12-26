"""Check the Cloudflare R2 connection: upload, read, link and delete a small test file.

    python manage.py check_storage
"""
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Check that uploads can be saved to Cloudflare R2 (uses the R2_* settings)."

    def handle(self, *args, **options):
        names = ["R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME"]
        missing = [n for n in names if not getattr(settings, n, "")]
        if missing:
            raise CommandError("Missing settings: " + ", ".join(missing) + ". Add them to .env or Render.")

        from elearning_platform.storage import PrivateMediaStorage
        storage = PrivateMediaStorage(**settings_options())
        name = f"_storage_check/{uuid.uuid4().hex}.txt"
        try:
            saved = storage.save(name, ContentFile(b"LearningSpot storage check"))
            self.stdout.write(f"Uploaded   {saved}")
            with storage.open(saved) as fh:
                ok = fh.read() == b"LearningSpot storage check"
            self.stdout.write(f"Read back  {'OK' if ok else 'DIFFERENT CONTENT'}")
            link = storage.signed_url(saved)
            self.stdout.write(f"Signed link created ({link.split('?')[0].split('/')[2]})")
            storage.delete(saved)
            self.stdout.write("Deleted    test file")
        except Exception as exc:
            raise CommandError(f"R2 check failed: {exc.__class__.__name__}: {exc}")
        active = settings.STORAGES["default"]["BACKEND"].endswith("PrivateMediaStorage")
        self.stdout.write(self.style.SUCCESS(
            "Cloudflare R2 works." + ("" if active else " (These settings keep uploads on the local disk.)")))


def settings_options():
    return {
        "bucket_name": settings.R2_BUCKET_NAME,
        "endpoint_url": f"https://{settings.R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
        "access_key": settings.R2_ACCESS_KEY_ID,
        "secret_key": settings.R2_SECRET_ACCESS_KEY,
        "region_name": "auto",
        "signature_version": "s3v4",
        "default_acl": None,
        "querystring_auth": True,
        "querystring_expire": 300,
        "file_overwrite": False,
    }

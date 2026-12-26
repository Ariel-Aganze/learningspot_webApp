"""Copy files from the local media folder into Cloudflare R2.

    python manage.py copy_media_to_r2            # show what would be copied
    python manage.py copy_media_to_r2 --apply    # copy (skips files already in R2)

Only files that the database still points at are copied, unless --all is given.
"""
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from .check_storage import settings_options


class Command(BaseCommand):
    help = "Copy local media files into Cloudflare R2."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Really copy (default: only list).")
        parser.add_argument("--all", action="store_true", help="Also copy files no database row uses.")

    def handle(self, *args, **options):
        if not all(getattr(settings, n, "") for n in
                   ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET_NAME")):
            raise CommandError("Set the R2_* settings first (see check_storage).")
        from elearning_platform.storage import PrivateMediaStorage, referenced_files
        storage = PrivateMediaStorage(**settings_options())
        root = Path(settings.MEDIA_ROOT)
        if not root.exists():
            raise CommandError(f"No media folder at {root}")
        wanted = None if options["all"] else referenced_files()

        copied = skipped = 0
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            name = path.relative_to(root).as_posix()
            if wanted is not None and name not in wanted:
                continue
            if storage.exists(name):
                skipped += 1
                continue
            if options["apply"]:
                with path.open("rb") as fh:
                    saved = storage._save(name, File(fh, name=name))
                self.stdout.write(f"copied  {saved}")
            else:
                self.stdout.write(f"to copy {name}")
            copied += 1
        verb = "Copied" if options["apply"] else "Would copy"
        self.stdout.write(self.style.SUCCESS(f"{verb} {copied} file(s); {skipped} already in R2."))
        if not options["apply"] and copied:
            self.stdout.write("Run again with --apply to copy them.")

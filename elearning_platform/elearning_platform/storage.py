"""Where uploaded files live: Cloudflare R2 in production, the local disk otherwise.

R2 is switched on by the R2_* environment variables (see settings). The bucket
stays private: every link on the site points at /media/<path>, which goes
through `protected_media` (the access rules), and that view then redirects to
a short-lived signed R2 address.

The helpers at the bottom list and delete files the same way whichever
storage is in use, for the admin Media page.
"""
import mimetypes
from datetime import datetime, timezone as dt_timezone

from django.conf import settings
from django.core.files.storage import default_storage
from django.utils.encoding import filepath_to_uri

try:
    from storages.backends.s3 import S3Storage
except ImportError:  # django-storages not installed (it is in requirements.txt)
    S3Storage = object


class PrivateMediaStorage(S3Storage):
    """S3/R2 storage whose public URLs go through the access-controlled media view."""

    def url(self, name, parameters=None, expire=None, http_method=None):
        return settings.MEDIA_URL + filepath_to_uri(name)

    def signed_url(self, name, expire=None):
        return super().url(name, expire=expire)


def uses_cloud_storage(storage=None):
    return hasattr(storage or default_storage, "signed_url")


def safe_name(path):
    """A storage path we're willing to touch: relative, no '..' parts."""
    path = (path or "").strip().replace("\\", "/")
    if not path or path.startswith("/") or any(part in ("", ".", "..") for part in path.split("/")):
        return None
    return path


def list_media(storage=None):
    """Every uploaded file as dicts: name, path, size, modified, type, folder."""
    storage = storage or default_storage
    files = []
    if uses_cloud_storage(storage):
        for obj in storage.bucket.objects.all():
            files.append(_info(obj.key, obj.size, obj.last_modified))
    else:
        from pathlib import Path
        root = Path(storage.location)
        if root.exists():
            for file_path in root.rglob("*"):
                if file_path.is_file():
                    stat = file_path.stat()
                    modified = datetime.fromtimestamp(stat.st_mtime, tz=dt_timezone.utc)
                    files.append(_info(file_path.relative_to(root).as_posix(), stat.st_size, modified))
    return files


def _info(path, size, modified):
    folder, _, name = path.rpartition("/")
    return {
        "name": name,
        "path": path,
        "size": size,
        "size_mb": round(size / (1024 * 1024), 2),
        "modified": modified,
        "type": mimetypes.guess_type(name)[0] or "unknown",
        "folder": folder or "root",
    }


def delete_media(path, storage=None):
    """Delete one file. Returns its size in bytes, or None if it wasn't found."""
    storage = storage or default_storage
    name = safe_name(path)
    if name is None or not storage.exists(name):
        return None
    size = storage.size(name)
    storage.delete(name)
    return size


def referenced_files():
    """Paths of every file that some database row still points at."""
    from django.apps import apps
    from django.db.models import FileField

    names = set()
    for model in apps.get_models():
        fields = [f.name for f in model._meta.get_fields() if isinstance(f, FileField)]
        for field in fields:
            names.update(n for n in model._default_manager.exclude(**{field: ""})
                         .exclude(**{f"{field}__isnull": True}).values_list(field, flat=True) if n)
    return names

"""Local development settings.

Uses your local Postgres (LOCAL_DATABASE_URL in .env) instead of the hosted
production database, sends real emails, and relaxes HTTPS-only cookie settings so login works on http://127.0.0.1.

Use it with:
    export DJANGO_SETTINGS_MODULE=elearning_platform.settings_local
    python manage.py runserver
"""
import dj_database_url
from decouple import config

from .settings import *  # noqa: F401,F403

LOCAL_DATABASE_URL = config("LOCAL_DATABASE_URL")

DATABASES = {
    "default": dj_database_url.parse(LOCAL_DATABASE_URL, conn_max_age=0, ssl_require=False),
}

# Safety net: refuse to start if this ever points at a non-local server.
_host = DATABASES["default"].get("HOST", "")
if _host not in ("localhost", "127.0.0.1", "::1", ""):
    raise RuntimeError(f"settings_local must use a local database, not {_host!r}")

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]

# Emails are sent for real (through the normal email settings in .env).
# Set LOCAL_SEND_REAL_EMAIL=False in .env to print them in the runserver terminal instead.
if config("LOCAL_SEND_REAL_EMAIL", default=True, cast=bool):
    # Same as the normal SMTP backend, but uses certifi's certificate list so
    # Gmail works even if this Mac's SSL_CERT_FILE is broken.
    EMAIL_BACKEND = "elearning_platform.local_email.EmailBackend"
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# Plain http locally.
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_SSL_REDIRECT = False
SECURE_HSTS_SECONDS = 0
SITE_URL = "http://127.0.0.1:8000"

# Serve static files without needing collectstatic.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

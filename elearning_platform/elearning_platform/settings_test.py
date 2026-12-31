"""Settings for running the test suite locally/CI.

Uses an in-memory SQLite DB and in-memory email so tests never touch the
production Postgres database or send real emails.
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("EMAIL_HOST_USER", "test@example.com")
os.environ.setdefault("EMAIL_HOST_PASSWORD", "test")
os.environ.setdefault("SECRET_KEY", "test-secret-key")

from .settings import *  # noqa: E402,F401,F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
SECURE_SSL_REDIRECT = False
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# Tests never call Gemini: the AI client is mocked where needed.
GEMINI_API_KEY = ""
FLUTTERWAVE_SECRET_KEY = ""
PESAPAL_CONSUMER_KEY = ""
PESAPAL_CONSUMER_SECRET = ""
PESAPAL_IPN_ID = ""
PESAPAL_IPN_URL = ""
PESAPAL_ENV = "sandbox"
FLUTTERWAVE_WEBHOOK_HASH = ""

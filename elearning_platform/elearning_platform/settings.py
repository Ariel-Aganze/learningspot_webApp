import os
from pathlib import Path

from decouple import config
import dj_database_url


# =============================================================================
# BASE CONFIGURATION
# =============================================================================

BASE_DIR = Path(__file__).resolve().parent.parent


# =============================================================================
# SECURITY / ENVIRONMENT
# =============================================================================

SECRET_KEY = config("SECRET_KEY")

DEBUG = config("DEBUG", default=False, cast=bool)


# =============================================================================
# HOSTS
# =============================================================================

ALLOWED_HOSTS = [
    host.strip()
    for host in config(
        "ALLOWED_HOSTS",
        default="127.0.0.1,localhost",
    ).split(",")
    if host.strip()
]


# =============================================================================
# CSRF
# =============================================================================

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in config(
        "CSRF_TRUSTED_ORIGINS",
        default="",
    ).split(",")
    if origin.strip()
]


# =============================================================================
# ERROR HANDLERS
# =============================================================================

handler404 = "elearning_platform.views.custom_404_view"
handler500 = "elearning_platform.views.custom_500_view"
handler403 = "elearning_platform.views.custom_403_view"
handler400 = "elearning_platform.views.custom_400_view"


# =============================================================================
# APPLICATION DEFINITION
# =============================================================================

INSTALLED_APPS = [
    # Django
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Third-party
    "crispy_forms",
    "crispy_bootstrap5",
    "django_extensions",

    # Custom apps
    "accounts",
    "courses",
    "quizzes",
    "events",
    "notifications",
    "subscriptions",
    "newsletter",
    "partners",
    "news",
    "certificates",
    "assistant",
    "payments",
]


# =============================================================================
# MIDDLEWARE
# =============================================================================

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",

    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",

    # Custom middleware
    "accounts.middleware.SessionSecurityMiddleware",
    "accounts.middleware.CourseAccessMiddleware",
    "accounts.middleware.OrganizationSubscriptionMiddleware",
    "accounts.middleware.OrganizationAccessMiddleware",
]


# =============================================================================
# URL / WSGI
# =============================================================================

ROOT_URLCONF = "elearning_platform.urls"

WSGI_APPLICATION = "elearning_platform.wsgi.application"


# =============================================================================
# TEMPLATES
# =============================================================================

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            BASE_DIR / "templates",
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "subscriptions.context_processors.subscription_context",
                "accounts.context_processors.admin_alerts",
                "accounts.portal.student_portal",
                "assistant.context_processors.assistant",
                "payments.context_processors.online_payments",
            ],
        },
    },
]


# =============================================================================
# DATABASE
# =============================================================================

DATABASES = {
    "default": dj_database_url.parse(
        config("DATABASE_URL"),
        conn_max_age=600,
        ssl_require=config(
            "DB_SSL_REQUIRE",
            default=True,
            cast=bool,
        ),
    )
}

DATABASES["default"]["OPTIONS"] = {
    "options": "-c search_path=public",
}


# =============================================================================
# LOGGING
# =============================================================================

LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,

    "formatters": {
        "verbose": {
            "format": (
                "{levelname} {asctime} {module} "
                "{process:d} {thread:d} {message}"
            ),
            "style": "{",
        },
        "simple": {
            "format": "{levelname} {message}",
            "style": "{",
        },
    },

    "handlers": {
        "file": {
            "level": "ERROR",
            "class": "logging.FileHandler",
            "filename": LOG_DIR / "django_errors.log",
            "formatter": "verbose",
        },
        "console": {
            "level": "ERROR",
            "class": "logging.StreamHandler",
            "formatter": "simple",
        },
    },

    "root": {
        "handlers": ["file", "console"],
        "level": "ERROR",
    },

    "loggers": {
        "django": {
            "handlers": ["file", "console"],
            "level": "ERROR",
            "propagate": False,
        },
    },
}


# =============================================================================
# SITE CONFIGURATION
# =============================================================================

SITE_URL = config(
    "SITE_URL",
    default="http://127.0.0.1:8000",
)

SITE_NAME = config(
    "SITE_NAME",
    default="LearningSpot",
)


# =============================================================================
# ONLINE PAYMENTS (Pesapal, or Flutterwave)
# =============================================================================
# With keys, students pay by Mobile Money or card and get access as soon as
# the payment is confirmed. Without keys, the old "pay then upload a
# screenshot" flow is used. Pesapal is used when both are set.
PAYMENT_CURRENCY = config("PAYMENT_CURRENCY", default="RWF")

# Pesapal (https://developer.pesapal.com). PESAPAL_ENV: "sandbox" for testing
# (with Pesapal's published test keys), "live" with your business account keys.
PESAPAL_CONSUMER_KEY = config("PESAPAL_CONSUMER_KEY", default="")
PESAPAL_CONSUMER_SECRET = config("PESAPAL_CONSUMER_SECRET", default="")
PESAPAL_ENV = config("PESAPAL_ENV", default="sandbox")
# Optional: a fixed notification id/URL. By default the site registers
# https://<your-domain>/payments/webhook/pesapal/ with Pesapal by itself.
PESAPAL_IPN_ID = config("PESAPAL_IPN_ID", default="")
PESAPAL_IPN_URL = config("PESAPAL_IPN_URL", default="")

# Flutterwave (alternative)
FLUTTERWAVE_SECRET_KEY = config("FLUTTERWAVE_SECRET_KEY", default="")
# The "secret hash" set under Settings > Webhooks in the Flutterwave dashboard.
FLUTTERWAVE_WEBHOOK_HASH = config("FLUTTERWAVE_WEBHOOK_HASH", default="")
# Optional: limit the methods shown at checkout, e.g. "mobilemoneyrwanda,card".
# Empty shows every method enabled on the Flutterwave account.
FLUTTERWAVE_PAYMENT_OPTIONS = config("FLUTTERWAVE_PAYMENT_OPTIONS", default="")
FLUTTERWAVE_LOGO_URL = config("FLUTTERWAVE_LOGO_URL", default="")


# =============================================================================
# AI ASSISTANT (Google Gemini)
# =============================================================================
# Get a key at https://aistudio.google.com. Without a key the assistant only
# offers its quick-help answers and the AI tools are hidden.
GEMINI_API_KEY = config("GEMINI_API_KEY", default="")
GEMINI_MODEL = config("GEMINI_MODEL", default="gemini-3.1-flash-lite")
AI_ASSISTANT_ENABLED = config("AI_ASSISTANT_ENABLED", default=True, cast=bool)

# Daily request limits, so one person can't use up the free Gemini quota.
# Keep AI_DAILY_LIMIT a little under the model's free requests-per-day.
AI_LIMITS = {
    "visitor": config("AI_LIMIT_VISITOR", default=15, cast=int),       # per visitor (IP) per day
    "student": config("AI_LIMIT_STUDENT", default=40, cast=int),       # per student per day
    "staff": config("AI_LIMIT_STAFF", default=100, cast=int),          # per teacher/admin per day
    "visitors_total": config("AI_LIMIT_VISITORS_TOTAL", default=300, cast=int),  # all visitors together
    "total": config("AI_DAILY_LIMIT", default=900, cast=int),          # everyone together
    "per_minute": config("AI_LIMIT_PER_MINUTE", default=12, cast=int), # everyone together
}


# =============================================================================
# PASSWORD VALIDATION
# =============================================================================

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "MinimumLengthValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "CommonPasswordValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "NumericPasswordValidator"
        ),
    },
]


# =============================================================================
# INTERNATIONALIZATION
# =============================================================================

LANGUAGE_CODE = "en-us"

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


# =============================================================================
# STATIC FILES
# =============================================================================

STATIC_URL = "/static/"

STATICFILES_DIRS = [
    BASE_DIR / "static",
]

STATIC_ROOT = BASE_DIR / "staticfiles"

# Django 5.1+ removed STATICFILES_STORAGE; storages must be set via STORAGES.
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

# Don't 500 a page if a template references a static file missing from the
# manifest; fall back to the unhashed URL instead.
WHITENOISE_MANIFEST_STRICT = False


# =============================================================================
# MEDIA FILES
# =============================================================================

MEDIA_URL = "/media/"

MEDIA_ROOT = BASE_DIR / "media"

# Cloudflare R2: uploads are kept in a private R2 bucket when these are set
# (Render's own disk is wiped on every deploy). Without them, files are saved
# in MEDIA_ROOT. Links always go through /media/ (access rules), which
# redirects to a signed R2 address valid for R2_LINK_SECONDS.
R2_ACCOUNT_ID = config("R2_ACCOUNT_ID", default="")
R2_ACCESS_KEY_ID = config("R2_ACCESS_KEY_ID", default="")
R2_SECRET_ACCESS_KEY = config("R2_SECRET_ACCESS_KEY", default="")
R2_BUCKET_NAME = config("R2_BUCKET_NAME", default="")
R2_ENABLED = all([R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET_NAME])

if R2_ENABLED:
    STORAGES["default"] = {
        "BACKEND": "elearning_platform.storage.PrivateMediaStorage",
        "OPTIONS": {
            "bucket_name": R2_BUCKET_NAME,
            "endpoint_url": f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
            "access_key": R2_ACCESS_KEY_ID,
            "secret_key": R2_SECRET_ACCESS_KEY,
            "region_name": "auto",
            "signature_version": "s3v4",
            "default_acl": None,          # R2 has no ACLs; the bucket stays private
            "querystring_auth": True,
            "querystring_expire": config("R2_LINK_SECONDS", default=3600, cast=int),
            "file_overwrite": False,      # never replace a file with the same name
        },
    }


# =============================================================================
# DEFAULT PRIMARY KEY
# =============================================================================

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# =============================================================================
# CUSTOM USER MODEL
# =============================================================================

AUTH_USER_MODEL = "accounts.User"


# =============================================================================
# AUTHENTICATION
# =============================================================================

LOGIN_REDIRECT_URL = "dashboard"

LOGIN_URL = "login"

LOGOUT_REDIRECT_URL = "home"


# =============================================================================
# CRISPY FORMS
# =============================================================================

CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"

CRISPY_TEMPLATE_PACK = "bootstrap5"


# =============================================================================
# EMAIL
# =============================================================================

EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"

EMAIL_HOST = config(
    "EMAIL_HOST",
    default="smtp.gmail.com",
)

EMAIL_PORT = config(
    "EMAIL_PORT",
    default=587,
    cast=int,
)

EMAIL_USE_TLS = config(
    "EMAIL_USE_TLS",
    default=True,
    cast=bool,
)

EMAIL_HOST_USER = config("EMAIL_HOST_USER")

EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD")

# Extra addresses that receive admin notifications (new sign-ups, course
# enrollments, payment proofs), comma-separated. Active admin/superuser
# accounts with an email address are always notified as well.
ADMINS = [
    ("Admin", email.strip())
    for email in config("ADMIN_EMAILS", default="").split(",")
    if email.strip()
]

DEFAULT_FROM_EMAIL = config(
    "DEFAULT_FROM_EMAIL",
    default="LearningSpot <learningspotltd@gmail.com>",
)


# =============================================================================
# SESSION SECURITY
# =============================================================================

SESSION_COOKIE_AGE = config(
    "SESSION_COOKIE_AGE",
    default=7200,
    cast=int,
)

SESSION_SAVE_EVERY_REQUEST = config(
    "SESSION_SAVE_EVERY_REQUEST",
    default=True,
    cast=bool,
)

SESSION_EXPIRE_AT_BROWSER_CLOSE = config(
    "SESSION_EXPIRE_AT_BROWSER_CLOSE",
    default=True,
    cast=bool,
)

SESSION_COOKIE_HTTPONLY = config(
    "SESSION_COOKIE_HTTPONLY",
    default=True,
    cast=bool,
)

SESSION_COOKIE_SAMESITE = config(
    "SESSION_COOKIE_SAMESITE",
    default="Lax",
)

SESSION_COOKIE_NAME = config(
    "SESSION_COOKIE_NAME",
    default="elearning_sessionid",
)


# =============================================================================
# CSRF COOKIE SECURITY
# =============================================================================

CSRF_COOKIE_HTTPONLY = config(
    "CSRF_COOKIE_HTTPONLY",
    default=True,
    cast=bool,
)

CSRF_COOKIE_SAMESITE = config(
    "CSRF_COOKIE_SAMESITE",
    default="Lax",
)

CSRF_COOKIE_AGE = config(
    "CSRF_COOKIE_AGE",
    default=7200,
    cast=int,
)


# =============================================================================
# SESSION ENGINE
# =============================================================================

SESSION_ENGINE = "django.contrib.sessions.backends.db"


# =============================================================================
# INACTIVITY TIMEOUT
# =============================================================================

INACTIVE_SESSION_TIMEOUT = config(
    "INACTIVE_SESSION_TIMEOUT",
    default=3600,
    cast=int,
)

SESSION_WARNING_TIME = config(
    "SESSION_WARNING_TIME",
    default=300,
    cast=int,
)

# Optional absolute cap (seconds) on a login session, regardless of activity.
# 0 = disabled; inactivity is still enforced via INACTIVE_SESSION_TIMEOUT.
MAX_SESSION_DURATION = config(
    "MAX_SESSION_DURATION",
    default=0,
    cast=int,
)


# =============================================================================
# ADDITIONAL SECURITY
# =============================================================================

LOGOUT_ON_PASSWORD_CHANGE = config(
    "LOGOUT_ON_PASSWORD_CHANGE",
    default=True,
    cast=bool,
)

SECURE_BROWSER_XSS_FILTER = config(
    "SECURE_BROWSER_XSS_FILTER",
    default=True,
    cast=bool,
)

SECURE_CONTENT_TYPE_NOSNIFF = config(
    "SECURE_CONTENT_TYPE_NOSNIFF",
    default=True,
    cast=bool,
)

X_FRAME_OPTIONS = config(
    "X_FRAME_OPTIONS",
    default="DENY",
)


# =============================================================================
# HTTPS / HSTS
# =============================================================================

SECURE_SSL_REDIRECT = config(
    "SECURE_SSL_REDIRECT",
    default=False,
    cast=bool,
)

SESSION_COOKIE_SECURE = config(
    "SESSION_COOKIE_SECURE",
    default=False,
    cast=bool,
)

CSRF_COOKIE_SECURE = config(
    "CSRF_COOKIE_SECURE",
    default=False,
    cast=bool,
)

SECURE_HSTS_SECONDS = config(
    "SECURE_HSTS_SECONDS",
    default=0,
    cast=int,
)

SECURE_HSTS_INCLUDE_SUBDOMAINS = config(
    "SECURE_HSTS_INCLUDE_SUBDOMAINS",
    default=False,
    cast=bool,
)

SECURE_HSTS_PRELOAD = config(
    "SECURE_HSTS_PRELOAD",
    default=False,
    cast=bool,
)

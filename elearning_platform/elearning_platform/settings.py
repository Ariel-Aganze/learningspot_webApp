import os
from pathlib import Path
from decouple import config
import dj_database_url

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = config('SECRET_KEY')

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = False

ALLOWED_HOSTS = [
    '127.0.0.1',
    'localhost',
    'learningspot.onrender.com',
    'learningspotltd.org',
    '192.168.1.68',
    'c9a974691248.ngrok-free.app',
]

# For 404 errors
handler404 = 'elearning_platform.views.custom_404_view'

# For 500 errors  
handler500 = 'elearning_platform.views.custom_500_view'

# For 403 errors
handler403 = 'elearning_platform.views.custom_403_view'

# For 400 errors
handler400 = 'elearning_platform.views.custom_400_view'

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    
    # Third-party apps
    'crispy_forms',
    'crispy_bootstrap5',
    
    # Custom apps
    'accounts',
    'courses',
    'quizzes',
    'events',

    'django_extensions',
    'notifications',
    'subscriptions',
]

MIDDLEWARE = [
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'accounts.middleware.CourseAccessMiddleware',
    'accounts.middleware.OrganizationSubscriptionMiddleware',
    'accounts.middleware.OrganizationAccessMiddleware',
]

ROOT_URLCONF = 'elearning_platform.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [os.path.join(BASE_DIR, 'templates')],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'subscriptions.context_processors.subscription_context',
            ],
        },
    },
]


# Logging configuration to capture errors
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {process:d} {thread:d} {message}',
            'style': '{',
        },
        'simple': {
            'format': '{levelname} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'file': {
            'level': 'ERROR',
            'class': 'logging.FileHandler',
            'filename': BASE_DIR / 'logs' / 'django_errors.log',
            'formatter': 'verbose',
        },
        'console': {
            'level': 'ERROR',
            'class': 'logging.StreamHandler',
            'formatter': 'simple',
        },
    },
    'root': {
        'handlers': ['file', 'console'],
        'level': 'ERROR',
    },
    'loggers': {
        'django': {
            'handlers': ['file', 'console'],
            'level': 'ERROR',
            'propagate': False,
        },
    },
}



WSGI_APPLICATION = 'elearning_platform.wsgi.application'

# Database
# DATABASES = {
#     'default': {
#         'ENGINE': 'django.db.backends.postgresql',
#         'NAME': 'elearning_platform',  
#         'USER': 'postgres',  
#         'PASSWORD': 'arikuagz',  
#         'HOST': 'localhost',
#         'PORT': '5432',
#     }
# }


DATABASES = {
    'default': dj_database_url.parse(
        config('DATABASE_URL', cast=str),
        conn_max_age=600,
        ssl_require=True
    )
}

DATABASES['default']['OPTIONS'] = {
    'options': '-c search_path=public'
}


SITE_URL = 'https://learningspotltd.org'
# SITE_URL = 'https://c9a974691248.ngrok-free.app' 

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATICFILES_DIRS = [os.path.join(BASE_DIR, 'static')]
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')

STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'


# Media files
MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Custom user model
AUTH_USER_MODEL = 'accounts.User'

# Authentication settings
LOGIN_REDIRECT_URL = 'dashboard'
LOGIN_URL = 'login'
LOGOUT_REDIRECT_URL = 'home'

# Crispy forms settings
CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"
CRISPY_TEMPLATE_PACK = "bootstrap5"

CSRF_TRUSTED_ORIGINS = [
    'https://c9a974691248.ngrok-free.app',
    'https://learningspotltd.org',
    'https://learningspot.onrender.com',
    # more domains 
]

# Email configuration
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = 'smtp.gmail.com'
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = 'appdevmailfortesting@gmail.com'  # Use a real email address
EMAIL_HOST_PASSWORD = 'lyxs qnlg ougd ksoa'  # Use an app password for Gmail
DEFAULT_FROM_EMAIL = 'Learning Spot <appdevmailfortesting@gmail.com>'
SITE_NAME = 'LearningSpot'



# ===== SESSION SECURITY CONFIGURATION =====

# Session Configuration for Security
SESSION_COOKIE_AGE = 7200  # 2 hours in seconds (7200 seconds = 2 hours)
SESSION_SAVE_EVERY_REQUEST = True  # Refresh session on every request
SESSION_EXPIRE_AT_BROWSER_CLOSE = True  # Session expires when browser closes

# Session Cookie Security
# SESSION_COOKIE_SECURE = True  # Set to True when using HTTPS in production
SESSION_COOKIE_HTTPONLY = True  # Prevent JavaScript access to session cookies
SESSION_COOKIE_SAMESITE = 'Lax'  # CSRF protection
SESSION_COOKIE_NAME = 'elearning_sessionid'  # Custom session cookie name

# CSRF Cookie Security
# CSRF_COOKIE_SECURE = True  # Set to True when using HTTPS in production
CSRF_COOKIE_HTTPONLY = True  # Prevent JavaScript access to CSRF cookies
CSRF_COOKIE_SAMESITE = 'Lax'  # CSRF protection
CSRF_COOKIE_AGE = 7200  # Match session age

# Session Engine - Use database-backed sessions for better security
SESSION_ENGINE = 'django.contrib.sessions.backends.db'

# ===== INACTIVITY TIMEOUT CONFIGURATION =====

# Custom timeout settings
INACTIVE_SESSION_TIMEOUT = 3600  # 1 hour of inactivity before logout (in seconds)
SESSION_WARNING_TIME = 300  # 5 minutes warning before logout (in seconds)

# ===== ADDITIONAL SECURITY SETTINGS =====

# Force logout on password change
LOGOUT_ON_PASSWORD_CHANGE = True

# Secure headers
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'

# For production, uncomment these:
# SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31536000  # 1 year
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

if not DEBUG and not any(host.endswith('ngrok-free.app') for host in ALLOWED_HOSTS):
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
else:
    SECURE_SSL_REDIRECT = False
    SESSION_COOKIE_SECURE = False
    CSRF_COOKIE_SECURE = False


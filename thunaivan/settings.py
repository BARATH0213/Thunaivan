"""
Django settings for THUNAIVAN (துணைவன்) - A Global Helping Platform.
Configured for SQLite in local development and PostgreSQL (Neon) + WhiteNoise on Render.
"""

import os
from pathlib import Path
import dj_database_url
from django.contrib.messages import constants as message_constants
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment variables from .env file if present
load_dotenv(BASE_DIR / '.env')

# Security settings
SECRET_KEY = os.environ.get(
    'SECRET_KEY',
    'django-insecure-thunaivan-local-dev-only-change-in-production'
)

DEBUG = os.environ.get('DEBUG', 'True').lower() in ('true', '1', 'yes')

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get('ALLOWED_HOSTS', '127.0.0.1,localhost').split(',')
    if host.strip()
]

RENDER_EXTERNAL_HOSTNAME = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '').strip()
if RENDER_EXTERNAL_HOSTNAME and RENDER_EXTERNAL_HOSTNAME not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get('CSRF_TRUSTED_ORIGINS', '').split(',')
    if origin.strip()
]
if RENDER_EXTERNAL_HOSTNAME:
    CSRF_TRUSTED_ORIGINS.append(f'https://{RENDER_EXTERNAL_HOSTNAME}')
if '.onrender.com' in ALLOWED_HOSTS or os.environ.get('RENDER'):
    CSRF_TRUSTED_ORIGINS.append('https://*.onrender.com')
CSRF_TRUSTED_ORIGINS = list(dict.fromkeys(CSRF_TRUSTED_ORIGINS))


# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # THUNAIVAN apps
    'accounts',
    'requests',
    'offers',
    'messaging',
    'notifications',
    'reviews',
    'core',
    'appreciation',
    'safety',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'core.middleware.UATProtectionMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'thunaivan.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'notifications.context_processors.user_unread_counts',
                'safety.context_processors.safety_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'thunaivan.wsgi.application'


# Database configuration: SQLite locally, PostgreSQL via DATABASE_URL in production
DATABASE_URL = os.environ.get('DATABASE_URL')
if DATABASE_URL:
    DATABASES = {
        'default': dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=600,
            conn_health_checks=True,
            ssl_require=not DEBUG,
        )
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }


# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 8},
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


# Static files & WhiteNoise configuration
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
    },
}

# Media files (Profile photos) & Protected Evidence Storage
MEDIA_URL = '/media/'
MEDIA_ROOT = Path(os.environ.get('MEDIA_ROOT', str(BASE_DIR / 'media')))
PRIVATE_EVIDENCE_ROOT = Path(
    os.environ.get('PRIVATE_EVIDENCE_ROOT', str(BASE_DIR / 'private_evidence'))
)

# Optional persistent cloud avatar storage (Cloudinary HTTPS free tier)
CLOUDINARY_CLOUD_NAME = os.environ.get('CLOUDINARY_CLOUD_NAME', '').strip()
CLOUDINARY_API_KEY = os.environ.get('CLOUDINARY_API_KEY', '').strip()
CLOUDINARY_API_SECRET = os.environ.get('CLOUDINARY_API_SECRET', '').strip()

# Optional Web Push VAPID Public Key for PWA notifications
VAPID_PUBLIC_KEY = os.environ.get('VAPID_PUBLIC_KEY', '').strip()

# Portal Environment ('local', 'uat', or 'production')
ENVIRONMENT = os.environ.get('ENVIRONMENT', 'local').lower()
if ENVIRONMENT not in ('local', 'uat', 'production'):
    ENVIRONMENT = 'local'

IS_UAT = ENVIRONMENT == 'uat'
IS_PRODUCTION = ENVIRONMENT == 'production'

PRODUCTION_DOMAIN = os.environ.get('PRODUCTION_DOMAIN', '').strip()
UAT_DOMAIN = os.environ.get('UAT_DOMAIN', '').strip()

# UAT access protection (optional passcode/tester gate for staging deployments)
UAT_ACCESS_GATE_ENABLED = IS_UAT and (
    os.environ.get('UAT_ACCESS_GATE_ENABLED', 'False').lower() in ('true', '1', 'yes')
)
UAT_ACCESS_CODE = os.environ.get('UAT_ACCESS_CODE', '')
ADMIN_NOTIFICATION_EMAILS = [
    addr.strip()
    for addr in os.environ.get('ADMIN_NOTIFICATION_EMAILS', '').split(',')
    if addr.strip()
]

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Authentication backends (supports username, email, or verified mobile login)
AUTHENTICATION_BACKENDS = [
    'accounts.backends.EmailOrMobileOrUsernameBackend',
    'django.contrib.auth.backends.ModelBackend',
]

# Authentication redirects
LOGIN_URL = 'accounts:login'
LOGIN_REDIRECT_URL = 'core:dashboard'
LOGOUT_REDIRECT_URL = 'core:home'

# OTP & SMS Provider Configuration (never hardcode real secrets)
SMS_PROVIDER = os.environ.get('SMS_PROVIDER', 'dev' if DEBUG else 'twilio')
SMS_API_URL = os.environ.get('SMS_API_URL', '')
SMS_API_KEY = os.environ.get('SMS_API_KEY', '')
SMS_SENDER_ID = os.environ.get('SMS_SENDER_ID', 'THNAVN')
TWILIO_ACCOUNT_SID = os.environ.get('TWILIO_ACCOUNT_SID', '')
TWILIO_AUTH_TOKEN = os.environ.get('TWILIO_AUTH_TOKEN', '')
TWILIO_FROM_NUMBER = os.environ.get('TWILIO_FROM_NUMBER', '')

OTP_EXPIRY_MINUTES = int(os.environ.get('OTP_EXPIRY_MINUTES', '5'))
OTP_RESEND_COOLDOWN_SECONDS = int(os.environ.get('OTP_RESEND_COOLDOWN_SECONDS', '60'))
OTP_MAX_ATTEMPTS = int(os.environ.get('OTP_MAX_ATTEMPTS', '5'))
OTP_MAX_REQUESTS_PER_HOUR = int(os.environ.get('OTP_MAX_REQUESTS_PER_HOUR', '5'))
REG_AUTH_EXPIRY_MINUTES = int(os.environ.get('REG_AUTH_EXPIRY_MINUTES', '15'))

# Email & Brevo SMTP Preparation (console backend by default; Brevo SMTP when credentials are supplied)
EMAIL_PROVIDER = os.environ.get('EMAIL_PROVIDER', 'console').lower()
_email_backend = os.environ.get(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend',
)
DEFAULT_FROM_EMAIL = os.environ.get(
    'DEFAULT_FROM_EMAIL', 'THUNAIVAN <noreply@thunaivan.org>'
)
SUPPORT_EMAIL = os.environ.get('SUPPORT_EMAIL', 'thunaivansupport@gmail.com').strip()

BREVO_SMTP_HOST = os.environ.get('BREVO_SMTP_HOST', 'smtp-relay.brevo.com')
BREVO_SMTP_PORT = int(os.environ.get('BREVO_SMTP_PORT', os.environ.get('EMAIL_PORT', '587')))
BREVO_SMTP_LOGIN = os.environ.get('BREVO_SMTP_LOGIN', os.environ.get('EMAIL_HOST_USER', ''))
BREVO_SMTP_KEY = os.environ.get('BREVO_SMTP_KEY', os.environ.get('EMAIL_HOST_PASSWORD', ''))
BREVO_API_KEY = os.environ.get('BREVO_API_KEY', '').strip()
_smtp_host = os.environ.get('EMAIL_HOST', '') or (
    BREVO_SMTP_HOST if EMAIL_PROVIDER in ('brevo', 'smtp') else ''
)
_use_brevo_api = bool(BREVO_API_KEY) and EMAIL_PROVIDER in (
    'brevo', 'brevo_api', 'brevo-api', 'brevoapi', 'console'
)
_use_smtp = (
    not _use_brevo_api
    and (
        _email_backend == 'django.core.mail.backends.smtp.EmailBackend'
        or (EMAIL_PROVIDER in ('brevo', 'smtp') and bool(_smtp_host) and bool(BREVO_SMTP_LOGIN) and bool(BREVO_SMTP_KEY))
    )
)

if _use_brevo_api:
    EMAIL_ACTIVE_MODE = 'brevo_api'
    MAILERS = {
        'default': {
            'BACKEND': _email_backend,
        }
    }
    if not DEBUG:
        SILENCED_SYSTEM_CHECKS = ['mail.E001']
elif _use_smtp:
    EMAIL_ACTIVE_MODE = 'brevo_smtp' if 'brevo' in _smtp_host.lower() or EMAIL_PROVIDER == 'brevo' else 'smtp'
    MAILERS = {
        'default': {
            'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
            'OPTIONS': {
                'host': _smtp_host,
                'port': BREVO_SMTP_PORT,
                'use_tls': os.environ.get('EMAIL_USE_TLS', 'True').lower()
                in ('true', '1', 'yes'),
                'username': BREVO_SMTP_LOGIN,
                'password': BREVO_SMTP_KEY,
                'timeout': int(os.environ.get('EMAIL_TIMEOUT', '8')),
            },
        }
    }
else:
    EMAIL_ACTIVE_MODE = 'uat_test_console' if IS_UAT else 'console'
    MAILERS = {
        'default': {
            'BACKEND': _email_backend,
        }
    }
    if not DEBUG and 'console' in _email_backend:
        # Console fallback is intentional on initial deploy before Brevo SMTP credentials are added.
        SILENCED_SYSTEM_CHECKS = ['mail.E001']

MESSAGE_TAGS = {
    message_constants.ERROR: 'danger',
}

# Ensure Django request/500 tracebacks appear cleanly in Render Logs
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
        },
    },
    'loggers': {
        'django.request': {
            'handlers': ['console'],
            'level': 'ERROR',
            'propagate': False,
        },
        'core.email_service': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
    },
}

# Production security hardening
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = os.environ.get('SECURE_SSL_REDIRECT', 'True').lower() in ('true', '1', 'yes')
    SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = os.environ.get('SECURE_HSTS_INCLUDE_SUBDOMAINS', 'True').lower() in ('true', '1', 'yes')
    SECURE_HSTS_PRELOAD = os.environ.get('SECURE_HSTS_PRELOAD', 'False').lower() in ('true', '1', 'yes')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'

"""
Django settings for the BRFD SOG Module.

All secrets and environment-specific values come from environment variables
(or a local .env file). See .env.example. Nothing here is host-specific.
Pattern copied from the BRFD Project Hub (config/settings.py).
"""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from config.database import database_from_url

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path):
    """Tiny .env reader so no extra library is needed. Real env vars win."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def env_list(name, default=""):
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-only-key-not-for-production"
    else:
        raise ImproperlyConfigured("Set DJANGO_SECRET_KEY (see .env.example).")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

# Render sets RENDER_EXTERNAL_HOSTNAME to the service's onrender.com name.
_render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _render_host:
    if _render_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_render_host)
    if f"https://{_render_host}" not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(f"https://{_render_host}")

# Django's admin site is off on purpose. Sign-in goes through the Hub (Phase 1)
# and the module has its own administrator pages.
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "hubconnect",
    "sop",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "hubconnect.auth.PersonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "sop.context.nav",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Database: SQLite for local work only. On the server, set DATABASE_URL to the
# PostgreSQL connection string (this module's own Neon project). Search in
# Phase 3 uses PostgreSQL full text, so real testing shall use PostgreSQL.
if os.environ.get("DATABASE_URL", "").strip():
    DATABASES = {"default": database_from_url(os.environ["DATABASE_URL"].strip())}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/Chicago"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# Local development serves static files straight from the project folders.
WHITENOISE_USE_FINDERS = DEBUG

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Hub connection (Phase 1). Names only here. Values come from the environment
# and are never stored in a file in this folder.
HUB_URL = os.environ.get("HUB_URL", "").strip().rstrip("/")
HUB_API_TOKEN = os.environ.get("HUB_API_TOKEN", "").strip()
# Hub sign-in (OpenID Connect). Client ID and secret come from the Hub admin and live in 1Password.
HUB_CLIENT_ID = os.environ.get("HUB_CLIENT_ID", "").strip()
HUB_CLIENT_SECRET = os.environ.get("HUB_CLIENT_SECRET", "").strip()
# Optional. Set only if the address the Hub has on file differs from what the server sees (proxy).
HUB_REDIRECT_URI = os.environ.get("HUB_REDIRECT_URI", "").strip()

# Ranks that make a person part of the Command tier (Hub PERMISSIONS-PLAN.md, decision 6), only when the
# Hub also says the rank may hold an elevated role. The exact rank spellings Requires BRFD verification
# against the Hub's rank list. Command grants nothing in v1; it is reserved for later.
COMMAND_RANKS = env_list("SOP_COMMAND_RANKS", "Deputy Fire Chief,Chief of Operations,Chief of Administration,Fire Chief")

# Default review cycle for a SOG, in months. Set on first publish when a SOG has no review date yet.
# 12 months follows the earlier project decision N2; the cycle itself Requires BRFD verification.
REVIEW_MONTHS = int(os.environ.get("SOP_REVIEW_MONTHS", "12") or 12)

# Importing a whole folder sends about 160 files in one request. Django's default limit is 100.
DATA_UPLOAD_MAX_NUMBER_FILES = 300

LOGIN_URL = "/signin/"
SESSION_COOKIE_AGE = 12 * 60 * 60
SESSION_COOKIE_SAMESITE = "Lax"

# Hardening that only applies when DEBUG is off (production).
if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "0"))
    if env_bool("DJANGO_BEHIND_PROXY", False):
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "stream": "ext://sys.stdout",
                             "formatter": "plain"}},
    "loggers": {
        "hubconnect": {"handlers": ["console"], "level": os.environ.get("SOP_LOG_LEVEL", "INFO"), "propagate": False},
        "sop": {"handlers": ["console"], "level": os.environ.get("SOP_LOG_LEVEL", "INFO"), "propagate": False},
    },
}

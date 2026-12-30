"""
Base Django settings shared across environments.

Environment-specific overrides live in development.py (and later production.py).
Secrets and connection details come from environment variables; nothing
sensitive is hard-coded here.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# config/settings/base.py -> project root is three parents up.
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Load .env if present (no-op in production where env is injected directly).
load_dotenv(BASE_DIR / ".env")


def env(key, default=None):
    return os.environ.get(key, default)


def env_bool(key, default=False):
    val = os.environ.get(key)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def env_int(key, default):
    try:
        return int(os.environ.get(key, default))
    except (TypeError, ValueError):
        return default


SECRET_KEY = env("DJANGO_SECRET_KEY", "insecure-dev-key-change-me")
DEBUG = env_bool("DJANGO_DEBUG", False)
ALLOWED_HOSTS = [
    h.strip()
    for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if h.strip()
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # GeoDjango
    "django.contrib.gis",
    "rest_framework",
    # Local apps
    "apps.core",
    "apps.accounts",
    "apps.farms",
    "apps.operations",
    "apps.flights",
    "apps.processing",
    "apps.products",
    "apps.analysis",
    "apps.qc",
    "apps.trees",
    "apps.api",
]

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
}

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Before any body is read (CSRF reads it in process_view).
    "apps.core.middleware.RequestBodyLimitMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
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
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.accounts.context_processors.portal_identity",
                "apps.core.context_processors.site_meta",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "NAME": env("POSTGRES_DB", "drone_agri"),
        "USER": env("POSTGRES_USER", "drone"),
        "PASSWORD": env("POSTGRES_PASSWORD", "drone"),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5432"),
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---- Auth routing ----
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:portal-home"
LOGOUT_REDIRECT_URL = "accounts:login"

# Public marketing contact. Keep inquiries out of the application database
# until retention and consent requirements for a proper intake form are set.
DEMO_REQUEST_EMAIL = env("DEMO_REQUEST_EMAIL", "hello@verdant.ph")

# ---- Public site identity (SEO / social / structured data) ----
# Canonical origin used to build absolute URLs for <link rel="canonical">,
# Open Graph tags, the sitemap, and JSON-LD. No trailing slash. Override per
# environment with DJANGO_SITE_URL so staging never emits production links.
SITE_URL = env("DJANGO_SITE_URL", "https://verdant.ph").rstrip("/")
SITE_NAME = "Verdant"

# ---- Uploads ----
MAX_UPLOAD_SIZE_MB = env_int("MAX_UPLOAD_SIZE_MB", 200)
MAX_UPLOAD_SIZE = MAX_UPLOAD_SIZE_MB * 1024 * 1024
# Georeferenced product originals (orthomosaics, DSM, DTM). This interim
# limit is what a synchronous request can safely handle.
# TODO: real orthomosaics are about 500 MB - 2 GB; files above this need
# queued / resumable upload (roadmap phases 2 and 5).
MAX_PRODUCT_UPLOAD_SIZE_MB = env_int("MAX_PRODUCT_UPLOAD_SIZE_MB", 500)
MAX_PRODUCT_UPLOAD_SIZE = MAX_PRODUCT_UPLOAD_SIZE_MB * 1024 * 1024
# Largest raster (width x height) accepted at ingest.
MAX_RASTER_PIXELS = env_int("MAX_RASTER_PIXELS", 2_000_000_000)
# Whole request bodies: staff (e.g. flight image batches) and everyone else.
MAX_REQUEST_BODY_MB = env_int("MAX_REQUEST_BODY_MB", 2048)
MAX_ANONYMOUS_BODY_MB = env_int("MAX_ANONYMOUS_BODY_MB", 10)
# Free space that must remain on the media volume after an upload.
MIN_FREE_DISK_MB = env_int("MIN_FREE_DISK_MB", 512)
# Stream large uploads to disk rather than buffering in memory.
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FILES = 2000

ALLOWED_IMAGE_EXTENSIONS = [".jpg", ".jpeg", ".tif", ".tiff", ".png"]

# ---- Geospatial ----
# CRS everything vector is normalized to for storage.
DEFAULT_SRID = 4326

# Keyless MapLibre-compatible vector basemap. Override in production when a
# contracted or self-hosted provider is required.
MAP_BASE_STYLE_URL = env(
    "MAP_BASE_STYLE_URL",
    "https://tiles.openfreemap.org/styles/liberty",
)

# ---- Logging ----
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "{asctime} [{levelname}] {name}: {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django.db.backends": {"level": "WARNING"},
        "apps": {"level": "INFO", "propagate": True},
        "services": {"level": "INFO", "propagate": True},
    },
}

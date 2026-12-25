"""Production settings.

Imports everything from base and tightens security. All connection details
and secrets come from environment variables injected by the host; nothing
sensitive is hard-coded.

The database is a managed PostgreSQL (Neon) with the PostGIS extension. Set
DATABASE_URL to the Neon pooled connection string, e.g.

    postgresql://USER:PASSWORD@HOST/DB?sslmode=require

GeoDjango needs the PostGIS backend, so the engine is forced to
``django.contrib.gis.db.backends.postgis`` regardless of the URL scheme.
"""
import dj_database_url

from .base import *  # noqa: F401,F403
from .base import MIDDLEWARE, env, env_bool, env_int

# ---- Static files served by the app (WhiteNoise) ----
# No Node/CDN build stage ships static; the app serves its own collected
# static (admin, app.css, brand images) with compression + far-future caching.
MIDDLEWARE = [
    MIDDLEWARE[0],  # SecurityMiddleware stays first
    "whitenoise.middleware.WhiteNoiseMiddleware",
    *MIDDLEWARE[1:],
]
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

# ---- Core security ----
DEBUG = env_bool("DJANGO_DEBUG", False)

# SECRET_KEY must be provided; refuse to boot with the insecure dev default.
SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY or SECRET_KEY == "insecure-dev-key-change-me":
    raise RuntimeError(
        "DJANGO_SECRET_KEY must be set to a strong, unique value in production."
    )

# ALLOWED_HOSTS is required in production; no permissive default.
ALLOWED_HOSTS = [
    h.strip()
    for h in env("DJANGO_ALLOWED_HOSTS", "").split(",")
    if h.strip()
]
# Render injects RENDER_EXTERNAL_HOSTNAME (e.g. verdant-web.onrender.com).
# Trust it automatically so the service boots without duplicating the host in
# DJANGO_ALLOWED_HOSTS, mirroring the CSRF handling below.
_render_allowed_host = env("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _render_allowed_host and _render_allowed_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_allowed_host)
if not ALLOWED_HOSTS:
    raise RuntimeError(
        "DJANGO_ALLOWED_HOSTS must list the production hostname(s)."
    )

# Trust the host's proxy for the external scheme and CSRF origins.
# Django requires each CSRF origin to be a concrete "scheme://host" value;
# "*" is NOT accepted here (unlike ALLOWED_HOSTS). We therefore normalise the
# configured value: schemeless entries get an https:// scheme, and a bare "*"
# (or an empty value) falls back to Render's injected external hostname.
def _normalise_origin(value):
    value = value.strip()
    if not value or value == "*":
        return None
    if "://" not in value:
        value = f"https://{value}"
    return value


CSRF_TRUSTED_ORIGINS = [
    origin
    for origin in (
        _normalise_origin(o)
        for o in env("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    )
    if origin
]

# Prototype: Render injects RENDER_EXTERNAL_HOSTNAME, so CSRF works with no
# env config. No hard failure here if the list ends up empty.
_render_host = env("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _render_host:
    _render_origin = f"https://{_render_host}"
    if _render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_render_origin)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ---- Database (Neon / managed PostGIS) ----
# dj-database-url parses DATABASE_URL; conn_max_age keeps connections warm.
# Neon terminates idle connections, so health checks are enabled.
_db = dj_database_url.config(
    env="DATABASE_URL",
    conn_max_age=env_int("DB_CONN_MAX_AGE", 60),
    conn_health_checks=True,
    ssl_require=True,
)
if not _db:
    raise RuntimeError(
        "DATABASE_URL must be set to the Neon PostGIS connection string."
    )
# Force the GeoDjango PostGIS backend regardless of the URL scheme.
_db["ENGINE"] = "django.contrib.gis.db.backends.postgis"
DATABASES = {"default": _db}

# ---- HTTPS / transport security ----
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = env_int("DJANGO_HSTS_SECONDS", 60 * 60 * 24 * 30)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"

# ---- Email ----
# Default to SMTP via environment; fall back to console only if unset so a
# misconfiguration is visible rather than silently dropping mail.
EMAIL_BACKEND = env(
    "DJANGO_EMAIL_BACKEND",
    "django.core.mail.backends.smtp.EmailBackend",
)
EMAIL_HOST = env("EMAIL_HOST", "")
EMAIL_PORT = env_int("EMAIL_PORT", 587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "no-reply@verdant.ph")

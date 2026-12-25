"""Shared template context for every request."""
from django.conf import settings


def site_meta(request):
    """Expose canonical site identity for SEO/social/structured-data tags.

    Keeps templates free of hard-coded hostnames: canonical links, Open Graph
    URLs, and JSON-LD all build on SITE_URL so the same template renders the
    right absolute links in development, staging, and production.
    """
    return {
        "SITE_URL": settings.SITE_URL,
        "SITE_NAME": settings.SITE_NAME,
    }

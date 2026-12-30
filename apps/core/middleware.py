"""Bound request bodies before anything reads them.

Django spools a multipart body to disk as soon as CSRF checking or a view
touches it, so the size is checked from Content-Length first. Anonymous and
non-staff callers get a small cap. (WSGI reads no body without a
Content-Length, so omitting the header cannot bypass this.)
"""
from django.conf import settings
from django.http import HttpResponse

from apps.core.access import is_admin

_PRODUCT_UPLOAD_PATHS = (
    "/products/upload/",
    "/api/products",
    "/admin/products/",
)
# Room for multipart boundaries and the other form fields.
_OVERHEAD = 1024 * 1024


class RequestBodyLimitMiddleware:
    """Must sit after AuthenticationMiddleware."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        length = _content_length(request)
        if length > _anonymous_limit() and length > _limit(request):
            return HttpResponse(
                "Request body too large.",
                status=413,
                content_type="text/plain",
            )
        return self.get_response(request)


def _content_length(request):
    try:
        return int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        return 0


def _anonymous_limit():
    return settings.MAX_ANONYMOUS_BODY_MB * 1024 * 1024


def _limit(request):
    if not is_admin(_caller(request)):
        return _anonymous_limit()
    if request.path_info.startswith(_PRODUCT_UPLOAD_PATHS):
        return settings.MAX_PRODUCT_UPLOAD_SIZE + _OVERHEAD
    return settings.MAX_REQUEST_BODY_MB * 1024 * 1024


def _caller(request):
    """The session user, or an API client's Basic-auth user."""
    user = request.user
    if user.is_authenticated or not request.path_info.startswith("/api/"):
        return user
    from rest_framework.authentication import BasicAuthentication
    from rest_framework.exceptions import AuthenticationFailed

    try:
        result = BasicAuthentication().authenticate(request)
    except AuthenticationFailed:
        return user
    return result[0] if result else user

from rest_framework.permissions import SAFE_METHODS, BasePermission


class AuthenticatedReadAdminWrite(BasePermission):
    """Allow scoped reads to signed-in users and writes to staff only."""

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        return request.method in SAFE_METHODS or request.user.is_staff


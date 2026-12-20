from .services import primary_membership


def portal_identity(request):
    """Expose the authenticated user's company identity to the app shell."""
    membership = primary_membership(request.user)
    return {
        "portal_identity": {
            "is_client": bool(membership and not request.user.is_staff),
            "membership": membership,
            "organization": membership.organization if membership else None,
        }
    }

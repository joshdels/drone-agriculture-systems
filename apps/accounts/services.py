"""Organization identity and portal-routing policy."""

from .models import Membership, Organization


def active_memberships(user):
    """Active company memberships for an authenticated user."""
    if not user.is_authenticated:
        return Membership.objects.none()
    return Membership.objects.filter(
        user=user,
        status=Membership.Status.ACTIVE,
        organization__status=Organization.Status.ACTIVE,
    ).select_related("organization")


def primary_membership(user):
    """The company identity shown in the shell for this first portal phase."""
    return active_memberships(user).order_by("organization__name").first()


def portal_destination(user):
    """Named route for the user's portal after authentication."""
    if user.is_staff:
        return "overview:index"
    if active_memberships(user).exists():
        return "overview:client"
    # Preserve access for legacy explicitly assigned farm users.
    return "farms:list"

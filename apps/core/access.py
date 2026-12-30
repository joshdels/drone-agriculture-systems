"""Ownership/authorization helpers (repeatable across apps).

Access model (interim, pre-tenancy):

- An **admin** is a Django staff user (``is_staff=True``). Admins see every
  farm and everything beneath it, and are the only role that may create,
  edit or delete farms, operations and flights.
- A regular user sees explicitly assigned farms and, when they have an active
  organization membership, that company's farms and results, read-only.

Organization membership extends this interim access model while legacy farms
without an organization continue to use owner/manager visibility.
"""
from functools import wraps

from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404


def is_admin(user):
    """True for an authenticated staff user."""
    return bool(user.is_authenticated and user.is_staff)


def admin_required(view):
    """View decorator: deny-by-default unless the user is an admin."""

    @wraps(view)
    def _wrapped(request, *args, **kwargs):
        if not is_admin(request.user):
            raise PermissionDenied("Administrator access required.")
        return view(request, *args, **kwargs)

    return _wrapped


def visible_farms(user):
    """Farms this user may see.

    Admins see everything. Everyone else sees farms they own, farms explicitly
    assigned to them, and farms belonging to any active company membership.
    """
    from django.db.models import Q

    from apps.farms.models import Farm

    if is_admin(user):
        return Farm.objects.all()
    if not user.is_authenticated:
        return Farm.objects.none()
    return Farm.objects.filter(
        Q(owner=user)
        | Q(assignments__user=user, assignments__is_active=True)
        | Q(
            organization__memberships__user=user,
            organization__memberships__status="active",
            organization__status="active",
        )
    ).distinct()


# Backwards-compatible alias (previous name).
owned_farms = visible_farms


def get_farm(user, pk):
    return get_object_or_404(visible_farms(user), pk=pk)


def get_operation(user, pk):
    from apps.operations.models import Operation

    return get_object_or_404(
        Operation.objects.filter(farm__in=visible_farms(user)), pk=pk
    )


def visible_flights(user):
    """Flights this user may see: all for an admin, else any flight that
    covers at least one farm they can see."""
    from apps.flights.models import Flight

    if is_admin(user):
        return Flight.objects.all()
    return Flight.objects.filter(farms__in=visible_farms(user)).distinct()


def get_flight(user, pk):
    return get_object_or_404(visible_flights(user), pk=pk)


def _client_hidden(prefix=""):
    """Q matching products that only staff may see.

    Review status is deliberately not considered: there is no review
    pipeline yet (approval gating is Release B).
    """
    from django.db.models import Q

    from apps.products.models import Product

    return Q(**{f"{prefix}withdrawn_at__isnull": False}) | Q(**{
        f"{prefix}processing_status__in": [
            Product.ProcessingStatus.FAILED,
            Product.ProcessingStatus.QUARANTINED,
        ]
    })


def visible_products(user):
    """Products this user may see.

    Withdrawn, failed and quarantined ones are staff-only.
    """
    from apps.products.models import Product

    products = Product.objects.filter(operation__farm__in=visible_farms(user))
    if not is_admin(user):
        products = products.exclude(_client_hidden())
    return products


def visible_analyses(user):
    """Analyses of products this user may see."""
    from apps.analysis.models import Analysis

    analyses = Analysis.objects.filter(
        product__operation__farm__in=visible_farms(user)
    )
    if not is_admin(user):
        analyses = analyses.exclude(_client_hidden("product__"))
    return analyses


def _from_live_source(queryset):
    """Drop rows from a client-hidden product (no source is fine)."""
    from django.db.models import Q

    return queryset.filter(
        Q(source_product__isnull=True) | ~_client_hidden("source_product__")
    )


def visible_trees(user):
    """Trees this user may see."""
    from apps.trees.models import Tree

    trees = Tree.objects.filter(farm__in=visible_farms(user))
    return trees if is_admin(user) else _from_live_source(trees)


def visible_tree_revisions(user):
    """Tree revisions this user may see."""
    from apps.trees.models import TreeRevision

    revisions = TreeRevision.objects.filter(
        tree__farm__in=visible_farms(user)
    ).filter(tree__in=visible_trees(user))
    return revisions if is_admin(user) else _from_live_source(revisions)


def get_product(user, pk):
    return get_object_or_404(visible_products(user), pk=pk)


def get_analysis(user, pk):
    return get_object_or_404(visible_analyses(user), pk=pk)

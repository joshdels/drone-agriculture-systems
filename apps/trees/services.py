from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q

from .models import Tree, TreeRevision


def tree_counts(farm, trees=None):
    """Return authoritative totals calculated from current tree states.

    Pass ``trees`` (already permission-filtered) to count only those.
    """
    trees = farm.trees if trees is None else trees.filter(farm=farm)
    return trees.aggregate(
        total=Count("id"),
        active=Count("id", filter=Q(status=Tree.Status.ACTIVE)),
        inactive=Count("id", filter=Q(status=Tree.Status.INACTIVE)),
    )


@transaction.atomic
def create_tree(
    *, farm, location, edited_by, status=Tree.Status.ACTIVE,
    source_product=None, reason=""
):
    _validate_source(farm, source_product)
    tree = Tree.objects.create(
        farm=farm, location=location, status=status,
        source_product=source_product
    )
    _record_revision(tree, edited_by, reason)
    return tree


@transaction.atomic
def revise_tree(
    tree, *, edited_by, status=None, location=None, source_product=None,
    reason=""
):
    tree = Tree.objects.select_for_update().get(pk=tree.pk)
    next_source = source_product or tree.source_product
    _validate_source(tree.farm, next_source)
    if status is not None:
        tree.status = status
    if location is not None:
        tree.location = location
    if source_product is not None:
        tree.source_product = source_product
    tree.current_version += 1
    tree.save(
        update_fields=[
            "status", "location", "source_product", "current_version",
            "updated_at",
        ]
    )
    _record_revision(tree, edited_by, reason)
    return tree


def _validate_source(farm, source_product):
    if source_product and source_product.operation.farm_id != farm.pk:
        raise ValidationError("Tree source product must belong to its farm.")


def _record_revision(tree, edited_by, reason):
    return TreeRevision.objects.create(
        tree=tree,
        version=tree.current_version,
        location=tree.location,
        status=tree.status,
        edited_by=edited_by,
        reason=reason,
        source_product=tree.source_product,
    )


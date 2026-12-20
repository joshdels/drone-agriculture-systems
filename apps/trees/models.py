from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.db import models

from apps.core.models import UUIDTimeStampedModel


class Tree(UUIDTimeStampedModel):
    """The current, farm-scoped state of one mapped tree."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    farm = models.ForeignKey(
        "farms.Farm", on_delete=models.CASCADE, related_name="trees"
    )
    location = gis_models.PointField(srid=settings.DEFAULT_SRID)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.ACTIVE
    )
    current_version = models.PositiveIntegerField(default=1)
    source_product = models.ForeignKey(
        "products.Product",
        on_delete=models.PROTECT,
        related_name="trees",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["farm_id", "id"]
        indexes = [models.Index(fields=["farm", "status"])]

    def __str__(self):
        return f"Tree {self.pk} ({self.status})"


class TreeRevision(UUIDTimeStampedModel):
    """Immutable snapshot identifying who changed a tree and why."""

    tree = models.ForeignKey(
        Tree, on_delete=models.CASCADE, related_name="revisions"
    )
    version = models.PositiveIntegerField()
    location = gis_models.PointField(srid=settings.DEFAULT_SRID)
    status = models.CharField(max_length=16, choices=Tree.Status.choices)
    edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="tree_revisions",
    )
    reason = models.CharField(max_length=300, blank=True)
    source_product = models.ForeignKey(
        "products.Product",
        on_delete=models.PROTECT,
        related_name="tree_revisions",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["tree_id", "version"]
        constraints = [
            models.UniqueConstraint(
                fields=["tree", "version"], name="unique_tree_version"
            )
        ]

    def __str__(self):
        return f"{self.tree} v{self.version}"


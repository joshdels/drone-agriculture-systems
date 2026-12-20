from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.db import models
from django.urls import reverse

from apps.core.models import UUIDTimeStampedModel


class Farm(UUIDTimeStampedModel):
    """A physical agricultural property owned/managed by a user."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="farms",
    )
    # Non-admin users assigned to this farm. They get read-only visibility
    # of the farm and everything beneath it.
    managers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name="assigned_farms",
        blank=True,
        through="FarmAssignment",
        through_fields=("farm", "user"),
    )
    name = models.CharField(max_length=200)
    owner_name = models.CharField(max_length=200, blank=True)
    location = models.CharField(max_length=300, blank=True)
    description = models.TextField(blank=True)
    crop_type = models.CharField(max_length=120, blank=True)

    # Computed from boundary when available (hectares). Stored for listing.
    area_hectares = models.FloatField(null=True, blank=True)

    # Normalized to settings.DEFAULT_SRID (WGS84).
    boundary = gis_models.MultiPolygonField(
        srid=settings.DEFAULT_SRID, null=True, blank=True
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("farms:detail", args=[self.pk])
    organization = models.ForeignKey(
        "accounts.Organization",
        on_delete=models.PROTECT,
        related_name="farms",
        null=True,
        blank=True,
        help_text="Company that owns this farm; optional for legacy farms.",
    )


class FarmAssignment(UUIDTimeStampedModel):
    """An explicit, auditable manager assignment to a farm."""

    farm = models.ForeignKey(
        Farm, on_delete=models.CASCADE, related_name="assignments"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="farm_assignments",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="farm_assignments_made",
        null=True,
        blank=True,
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["farm", "user"], name="unique_farm_assignment"
            )
        ]

    def __str__(self):
        return f"{self.user} manages {self.farm}"

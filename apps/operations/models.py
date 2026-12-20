from django.db import models
from django.urls import reverse

from apps.core.models import UUIDTimeStampedModel


class Operation(UUIDTimeStampedModel):
    """A survey, activity or monitoring campaign on a farm."""

    class Type(models.TextChoices):
        GENERAL_MAPPING = "general_mapping", "General mapping"
        TREE_INVENTORY = "tree_inventory", "Tree inventory"
        CROP_MONITORING = "crop_monitoring", "Crop monitoring"
        TERRAIN = "terrain_assessment", "Terrain assessment"
        IRRIGATION = "irrigation_assessment", "Irrigation assessment"
        OTHER = "other", "Other"

    farm = models.ForeignKey(
        "farms.Farm", on_delete=models.CASCADE, related_name="operations"
    )
    flight = models.ForeignKey(
        "flights.Flight",
        on_delete=models.PROTECT,
        related_name="operations",
        null=True,
        blank=True,
        help_text="Optional capture flight that produced this survey.",
    )
    name = models.CharField(max_length=200)
    operation_type = models.CharField(
        max_length=40, choices=Type.choices, default=Type.GENERAL_MAPPING
    )
    description = models.TextField(blank=True)
    operation_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-operation_date", "name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("operations:detail", args=[self.pk])

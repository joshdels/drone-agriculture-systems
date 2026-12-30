from django.db import models
from django.urls import reverse

from apps.core.models import UUIDModel
from apps.core.storage import analysis_result_path


class Analysis(UUIDModel):
    """A versionable analytical result derived from a catalog product."""

    class Type(models.TextChoices):
        BOUNDARY = "boundary", "Farm boundary"
        ORTHO_METADATA = "ortho_metadata", "Orthomosaic metadata"
        ELEVATION = "elevation", "Elevation statistics"
        SLOPE = "slope", "Slope"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    created_at = models.DateTimeField(auto_now_add=True)
    product = models.ForeignKey(
        "products.Product", on_delete=models.PROTECT, related_name="analyses"
    )
    name = models.CharField(max_length=200)
    analysis_type = models.CharField(max_length=30, choices=Type.choices)
    parameters = models.JSONField(default=dict, blank=True)
    statistics = models.JSONField(default=dict, blank=True)
    result_file = models.FileField(
        upload_to=analysis_result_path, max_length=1024, null=True, blank=True
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    error_message = models.TextField(blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "analyses"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("analysis:detail", args=[self.pk])

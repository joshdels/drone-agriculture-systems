from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.db import models
from django.urls import reverse

from apps.core.models import UUIDModel, UUIDTimeStampedModel
from apps.core.storage import flight_image_path


class Flight(UUIDTimeStampedModel):
    """A drone flight / image collection session.

    A flight is a top-level capture event: a single flight can cover one or
    more farms (``farms``), so it is not nested under a single farm. Its
    optional ``coverage`` footprint is normalized to WGS84.
    """

    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        PROCESSING = "processing", "Processing"
        DELIVERED = "delivered", "Delivered"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="flights",
        null=True,
        blank=True,
    )
    # Farms this flight covers. Visibility flows through these.
    farms = models.ManyToManyField(
        "farms.Farm",
        related_name="flights",
        blank=True,
    )
    name = models.CharField(max_length=200)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PLANNED
    )
    flight_date = models.DateField(null=True, blank=True)
    drone_model = models.CharField(max_length=120, blank=True)
    flight_altitude = models.FloatField(
        null=True, blank=True, help_text="Metres above ground level."
    )
    sensor_type = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)

    # Optional flown footprint, normalized to settings.DEFAULT_SRID (WGS84).
    coverage = gis_models.MultiPolygonField(
        srid=settings.DEFAULT_SRID, null=True, blank=True
    )
    coverage_hectares = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["-flight_date", "name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("flights:detail", args=[self.pk])

    @property
    def image_count(self):
        return self.images.count()


class FlightImage(UUIDModel):
    """A single uploaded raw photograph. Originals are never modified."""

    created_at = models.DateTimeField(auto_now_add=True)
    flight = models.ForeignKey(
        Flight, on_delete=models.CASCADE, related_name="images"
    )
    original_filename = models.CharField(max_length=512)
    image = models.FileField(upload_to=flight_image_path, max_length=1024)
    file_size = models.BigIntegerField(default=0)

    # Raw EXIF/metadata dump, kept for provenance.
    metadata = models.JSONField(default=dict, blank=True)

    capture_timestamp = models.DateTimeField(null=True, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    altitude = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["original_filename"]

    def __str__(self):
        return self.original_filename


class FlightTrackPoint(UUIDModel):
    """One ordered GPS sample used to reconstruct a flight path."""

    flight = models.ForeignKey(
        Flight, on_delete=models.CASCADE, related_name="track_points"
    )
    sequence = models.PositiveIntegerField()
    location = gis_models.PointField(srid=settings.DEFAULT_SRID)
    captured_at = models.DateTimeField(null=True, blank=True)
    altitude = models.FloatField(
        null=True, blank=True, help_text="Metres above ground level."
    )

    class Meta:
        ordering = ["flight_id", "sequence"]
        constraints = [
            models.UniqueConstraint(
                fields=["flight", "sequence"],
                name="unique_flight_track_sequence",
            )
        ]

    def __str__(self):
        return f"{self.flight} track point {self.sequence}"

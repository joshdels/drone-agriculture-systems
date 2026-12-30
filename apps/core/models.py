"""Shared model building blocks used across apps.

The mixins are abstract; the only concrete table here is the platform-wide
``GISSettings`` singleton.
"""
import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class UUIDModel(models.Model):
    id = models.UUIDField(
        primary_key=True, default=uuid.uuid4, editable=False
    )

    class Meta:
        abstract = True


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class UUIDTimeStampedModel(UUIDModel, TimeStampedModel):
    class Meta:
        abstract = True


# Largest clip margin accepted, expressed in each supported unit.
CLIP_MARGIN_MAX = {"m": Decimal("100"), "ft": Decimal("328.08")}


class GISSettings(UUIDTimeStampedModel):
    """Platform-wide GIS defaults. At most one row exists."""

    class Unit(models.TextChoices):
        METRES = "m", "Metres"
        FEET = "ft", "Feet"

    singleton = models.BooleanField(default=True, unique=True, editable=False)
    clip_margin_value = models.DecimalField(
        max_digits=7, decimal_places=2, default=Decimal("10")
    )
    clip_margin_unit = models.CharField(
        max_length=2, choices=Unit.choices, default=Unit.METRES
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "GIS settings"
        verbose_name_plural = "GIS settings"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(singleton=True),
                name="gis_settings_singleton",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        clip_margin_unit="m",
                        clip_margin_value__gte=0,
                        clip_margin_value__lte=CLIP_MARGIN_MAX["m"],
                    )
                    | models.Q(
                        clip_margin_unit="ft",
                        clip_margin_value__gte=0,
                        clip_margin_value__lte=CLIP_MARGIN_MAX["ft"],
                    )
                ),
                name="gis_settings_margin_range",
            ),
        ]

    def clean(self):
        maximum = CLIP_MARGIN_MAX.get(self.clip_margin_unit)
        value = self.clip_margin_value
        if maximum is None or value is None:
            return  # Field validation reports these.
        if not 0 <= value <= maximum:
            raise ValidationError({
                "clip_margin_value": (
                    f"Enter a margin from 0 to {maximum} "
                    f"{self.clip_margin_unit}."
                )
            })

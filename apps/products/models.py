from django.db import models
from django.urls import reverse

from apps.core.models import UUIDModel, UUIDTimeStampedModel
from apps.core.storage import preview_path, product_path


class ProductKind(UUIDTimeStampedModel):
    """Admin-extensible classification for uploaded and derived products."""

    class DataType(models.TextChoices):
        RASTER = "raster", "Raster"
        VECTOR = "vector", "Vector"
        POINTS = "points", "Point collection"
        TABLE = "table", "Table"
        REPORT = "report", "Report"
        OTHER = "other", "Other"

    code = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=120)
    data_type = models.CharField(
        max_length=16, choices=DataType.choices, default=DataType.OTHER
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(UUIDModel):
    """A geospatial product uploaded or derived for a survey operation."""

    class Type(models.TextChoices):
        ORTHOMOSAIC = "orthomosaic", "Orthomosaic"
        DSM = "dsm", "Digital Surface Model"
        DTM = "dtm", "Digital Terrain Model"
        POINT_CLOUD = "point_cloud", "Point cloud"
        MODEL_3D = "model_3d", "3D model"
        REPORT = "report", "Processing report"
        RGB = "rgb", "RGB raster"
        NDVI = "ndvi", "NDVI raster"
        TREE_COUNT = "tree_count", "Tree-count result"
        OTHER = "other", "Other"

    created_at = models.DateTimeField(auto_now_add=True)
    operation = models.ForeignKey(
        "operations.Operation",
        on_delete=models.CASCADE,
        related_name="products",
    )
    kind = models.ForeignKey(
        ProductKind,
        on_delete=models.PROTECT,
        related_name="products",
        null=True,
        blank=True,
        help_text="Extensible product classification.",
    )
    name = models.CharField(max_length=200)
    product_type = models.CharField(
        max_length=20, choices=Type.choices, default=Type.OTHER
    )
    output_file = models.FileField(upload_to=product_path, max_length=1024)
    preview_file = models.ImageField(
        upload_to=preview_path, max_length=1024, null=True, blank=True
    )
    file_size = models.BigIntegerField(default=0)
    crs = models.CharField(max_length=64, blank=True)
    spatial_metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["product_type", "name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("products:detail", args=[self.pk])

    @property
    def is_raster(self):
        if self.kind_id:
            return self.kind.data_type == ProductKind.DataType.RASTER
        return self.product_type in {
            self.Type.ORTHOMOSAIC,
            self.Type.DSM,
            self.Type.DTM,
            self.Type.RGB,
            self.Type.NDVI,
        }

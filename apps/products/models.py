from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.db import models
from django.urls import reverse

from apps.core.models import UUIDModel, UUIDTimeStampedModel
from apps.core.storage import asset_path, preview_path, product_path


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

    class ProcessingStatus(models.TextChoices):
        UPLOADED = "uploaded", "Uploaded"
        VALIDATING = "validating", "Validating"
        GEOREF_OK = "georef_ok", "Georeference checked"
        CLIPPED = "clipped", "Clipped"
        DERIVING = "deriving", "Deriving products"
        # Client visibility (Release B) keys on this value.
        PROCESSED = "processed", "Processed"
        QUARANTINED = "quarantined", "Quarantined"
        FAILED = "failed", "Failed"

    class ReviewStatus(models.TextChoices):
        NOT_SUBMITTED = "not_submitted", "Not submitted"
        PENDING_QC1 = "pending_qc1", "Waiting for QC1"
        PENDING_QC2 = "pending_qc2", "Waiting for QC2"
        APPROVED = "approved", "Approved"
        RETURNED = "returned", "Returned"
        REJECTED = "rejected", "Rejected"

    created_at = models.DateTimeField(auto_now_add=True)
    operation = models.ForeignKey(
        "operations.Operation",
        on_delete=models.PROTECT,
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
    # Nullable only for rows created before uploads recorded their uploader.
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_products",
        null=True,
        blank=True,
    )
    processing_status = models.CharField(
        max_length=20,
        choices=ProcessingStatus.choices,
        default=ProcessingStatus.UPLOADED,
        db_default=ProcessingStatus.UPLOADED,
    )
    review_status = models.CharField(
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.NOT_SUBMITTED,
        db_default=ReviewStatus.NOT_SUBMITTED,
    )
    review_round = models.PositiveIntegerField(default=0, db_default=0)
    footprint = gis_models.MultiPolygonField(
        srid=settings.DEFAULT_SRID, null=True, blank=True
    )
    current_asset = models.ForeignKey(
        "products.ProductAsset",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    approved_asset = models.ForeignKey(
        "products.ProductAsset",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )

    # Withdrawn products are hidden from everyone but staff. Files and
    # history are kept; this is not erasure.
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    withdrawn_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="withdrawn_products",
        null=True,
        blank=True,
    )
    withdrawal_reason = models.TextField(
        blank=True, default="", db_default=""
    )

    class Meta:
        ordering = ["product_type", "name"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        withdrawn_at__isnull=True,
                        withdrawn_by__isnull=True,
                        withdrawal_reason="",
                    )
                    | (
                        models.Q(
                            withdrawn_at__isnull=False,
                            withdrawn_by__isnull=False,
                        )
                        & ~models.Q(withdrawal_reason="")
                    )
                ),
                name="product_withdrawal_audited",
            ),
            # Literal lists: Meta cannot see the nested choice classes.
            models.CheckConstraint(
                condition=models.Q(
                    processing_status__in=[
                        "uploaded", "validating", "georef_ok", "clipped",
                        "deriving", "processed", "quarantined", "failed",
                    ]
                ),
                name="product_processing_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    review_status__in=[
                        "not_submitted", "pending_qc1", "pending_qc2",
                        "approved", "returned", "rejected",
                    ]
                ),
                name="product_review_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(review_status="approved")
                    | models.Q(approved_asset__isnull=False)
                ),
                name="product_approved_has_asset",
            ),
        ]
        indexes = [
            models.Index(
                fields=["processing_status", "review_status"],
                name="product_status_idx",
            ),
            models.Index(
                fields=["review_status"],
                condition=models.Q(
                    review_status__in=["pending_qc1", "pending_qc2"]
                ),
                name="product_review_queue_idx",
            ),
        ]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("products:detail", args=[self.pk])

    @property
    def is_withdrawn(self):
        return self.withdrawn_at is not None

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


class ProductAsset(UUIDTimeStampedModel):
    """One versioned file of a product. The original is never replaced."""

    class Role(models.TextChoices):
        ORIGINAL = "original", "Original"
        CLIPPED = "clipped", "Clipped"
        PREVIEW = "preview", "Preview"
        DERIVED = "derived", "Derived"

    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="assets"
    )
    role = models.CharField(max_length=16, choices=Role.choices)
    variant = models.CharField(max_length=40, blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    file = models.FileField(upload_to=asset_path, max_length=1024)
    sha256 = models.CharField(max_length=64, blank=True)
    size = models.BigIntegerField(default=0)
    method = models.CharField(max_length=80, blank=True)
    method_version = models.CharField(max_length=40, blank=True)
    params = models.JSONField(default=dict, blank=True)
    source_asset = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="derived_assets",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["product", "role", "variant", "version"]
        constraints = [
            models.UniqueConstraint(
                fields=["product", "role", "variant", "version"],
                name="unique_product_asset_version",
            ),
            # Target of the composite "same product" foreign keys.
            models.UniqueConstraint(
                fields=["product", "id"], name="unique_asset_per_product"
            ),
            models.CheckConstraint(
                condition=models.Q(version__gte=1),
                name="asset_version_from_one",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(source_asset__isnull=True)
                    | ~models.Q(source_asset=models.F("id"))
                ),
                name="asset_not_own_source",
            ),
            models.CheckConstraint(
                condition=~models.Q(role="derived") | ~models.Q(variant=""),
                name="derived_asset_has_variant",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    role__in=["original", "clipped", "preview", "derived"]
                ),
                name="asset_role_valid",
            ),
            models.UniqueConstraint(
                fields=["product"],
                condition=models.Q(role="original"),
                name="one_original_per_product",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(role="original") | ~models.Q(sha256="")
                ),
                name="original_asset_has_checksum",
            ),
        ]

    def __str__(self):
        return f"{self.product} {self.role} v{self.version}"


class ValidationRun(UUIDTimeStampedModel):
    """One attempt at validating an asset with one validator version."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        PASSED = "passed", "Passed"
        FAILED = "failed", "Failed"
        ERROR = "error", "Error"

    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="validation_runs"
    )
    asset = models.ForeignKey(
        ProductAsset,
        on_delete=models.PROTECT,
        related_name="validation_runs",
    )
    attempt = models.PositiveIntegerField(default=1)
    validator_version = models.CharField(max_length=40)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING
    )
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["asset", "validator_version", "attempt"],
                name="unique_validation_attempt",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        "pending", "running", "passed", "failed", "error",
                    ]
                ),
                name="validation_run_status_valid",
            ),
        ]


class CheckResult(UUIDTimeStampedModel):
    """The outcome of one check inside a validation run."""

    class Severity(models.TextChoices):
        INFO = "info", "Info"
        WARNING = "warning", "Warning"
        ERROR = "error", "Error"

    run = models.ForeignKey(
        ValidationRun, on_delete=models.CASCADE, related_name="results"
    )
    code = models.CharField(max_length=60)
    severity = models.CharField(max_length=10, choices=Severity.choices)
    passed = models.BooleanField()
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["run", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["run", "code"], name="unique_check_per_run"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    severity__in=["info", "warning", "error"]
                ),
                name="check_result_severity_valid",
            ),
        ]


class BandDeclaration(UUIDTimeStampedModel):
    """What one band of an asset measures, and who or what said so."""

    class Role(models.TextChoices):
        RED = "red", "Red"
        GREEN = "green", "Green"
        BLUE = "blue", "Blue"
        RED_EDGE = "red_edge", "Red edge"
        NIR = "nir", "Near infrared"
        THERMAL = "thermal", "Thermal"
        ELEVATION = "elevation", "Elevation"
        INDEX = "index", "Index value"
        ALPHA = "alpha", "Alpha"
        OTHER = "other", "Other"

    class Source(models.TextChoices):
        SENSOR_METADATA = "sensor_metadata", "Sensor metadata"
        OPERATOR = "operator", "Operator"

    asset = models.ForeignKey(
        ProductAsset, on_delete=models.PROTECT, related_name="bands"
    )
    band_index = models.PositiveSmallIntegerField()
    role = models.CharField(max_length=16, choices=Role.choices)
    source = models.CharField(max_length=20, choices=Source.choices)
    declared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="band_declarations",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["asset", "band_index"]
        constraints = [
            models.UniqueConstraint(
                fields=["asset", "band_index", "source"],
                name="unique_band_declaration",
            ),
            models.CheckConstraint(
                condition=models.Q(band_index__gte=1),
                name="band_index_from_one",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(source="operator")
                    | models.Q(declared_by__isnull=False)
                ),
                name="operator_band_has_declarer",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    source__in=["sensor_metadata", "operator"]
                ),
                name="band_source_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    role__in=[
                        "red", "green", "blue", "red_edge", "nir",
                        "thermal", "elevation", "index", "alpha", "other",
                    ]
                ),
                name="band_role_valid",
            ),
        ]


class ProcessingRequest(UUIDTimeStampedModel):
    """A request for derived products from one product."""

    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        related_name="processing_requests",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="processing_requests",
    )

    class Meta:
        ordering = ["-created_at"]


class RequestedProduct(UUIDTimeStampedModel):
    """One requested output type and what became of it."""

    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        DEFERRED = "deferred", "Deferred"
        GENERATED = "generated", "Generated"
        UNAVAILABLE = "unavailable", "Unavailable"

    request = models.ForeignKey(
        ProcessingRequest, on_delete=models.CASCADE, related_name="items"
    )
    type = models.CharField(max_length=40)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.REQUESTED
    )
    output_asset = models.ForeignKey(
        ProductAsset,
        on_delete=models.PROTECT,
        related_name="requested_by_items",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["request", "type"]
        constraints = [
            models.UniqueConstraint(
                fields=["request", "type"], name="unique_requested_type"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        "requested", "deferred", "generated", "unavailable",
                    ]
                ),
                name="requested_product_status_valid",
            ),
        ]

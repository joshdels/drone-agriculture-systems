"""Product ingestion and provenance business logic.

Every product upload (web form, API, admin, seed) goes through
``ingest_upload`` so originals are checked, hashed and registered one way.
"""
import hashlib
import logging
import math
import os
import shutil
import time
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings
from django.contrib.gis.geos import MultiPolygon, Polygon
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.access import is_admin, visible_farms
from apps.core.geospatial import raster

from .models import Product, ProductAsset, ProductKind

logger = logging.getLogger(__name__)

_TIFF_MAGIC = (b"II*\0", b"MM\0*", b"II+\0", b"MM\0+")
_ELEVATION_TYPES = {Product.Type.DSM, Product.Type.DTM}


class UploadError(Exception):
    """The uploaded file cannot be accepted."""


def validate_upload(file, *, product_type="", kind=None, read_pixels=True):
    """Check that a file is an acceptable GeoTIFF of the declared type.

    Returns raster metadata. ``read_pixels=False`` skips the full pixel
    read, for early form feedback ahead of ``ingest_upload``.
    """
    types = {product_type, kind.code if kind else ""}
    if Product.Type.NDVI in types:
        raise UploadError(
            "NDVI uploads are not supported: the sensor bands behind them "
            "cannot be verified."
        )
    _check_signature(file)
    try:
        with _open_upload(file) as dataset:
            metadata = raster.dataset_metadata(dataset)
            _check_raster(metadata)
            metadata["wgs84_bounds"] = raster.wgs84_bounds(dataset)
            _check_bands(metadata, types)
            if read_pixels:
                raster.read_all_pixels(dataset)
    except UploadError:
        raise
    except raster.RasterError as exc:
        raise UploadError(str(exc)) from exc
    except Exception as exc:
        raise UploadError("The GeoTIFF could not be read.") from exc
    finally:
        file.seek(0)
    return metadata


def _check_signature(file):
    """Cheap size and magic-number checks before GDAL sees the file."""
    if not file or not file.size:
        raise UploadError("The file is empty.")
    if file.size > settings.MAX_PRODUCT_UPLOAD_SIZE:
        raise UploadError(
            "The file is larger than the "
            f"{settings.MAX_PRODUCT_UPLOAD_SIZE_MB} MB limit."
        )
    file.seek(0)
    head = file.read(4)
    file.seek(0)
    if head not in _TIFF_MAGIC:
        raise UploadError("Only GeoTIFF files are accepted.")


def _check_bands(metadata, types):
    if types & _ELEVATION_TYPES and metadata["data_band_count"] != 1:
        raise UploadError("A DSM or DTM must have exactly one data band.")


def _check_raster(metadata):
    """Require a CRS and dimensions this server can safely process."""
    if not metadata["crs"]:
        raise UploadError(
            "The GeoTIFF has no coordinate reference system (CRS)."
        )
    pixels = metadata["width"] * metadata["height"]
    if (
        pixels > settings.MAX_RASTER_PIXELS
        or metadata["band_count"] > raster.MAX_BANDS
        or metadata["block_pixels"] > raster.MAX_BLOCK_PIXELS
    ):
        raise UploadError(
            "The raster's dimensions, band count or block size are too "
            "large to process."
        )


@contextmanager
def _open_upload(file):
    """Open an upload read-only; large ones are already spooled to disk."""
    if hasattr(file, "temporary_file_path"):
        with raster.open_raster(file.temporary_file_path()) as dataset:
            yield dataset
        return
    from rasterio.io import MemoryFile

    with MemoryFile(file.read()) as memory:
        with memory.open(driver="GTiff") as dataset:
            yield dataset


def _footprint(bounds):
    return MultiPolygon(
        Polygon.from_bbox(bounds), srid=settings.DEFAULT_SRID
    )


def _json_safe(value):
    """PostgreSQL JSON has no NaN or Infinity (both occur as nodata)."""
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    return value


def checksum(file):
    """Stream a file-like object to (sha256 hex digest, size in bytes)."""
    digest = hashlib.sha256()
    size = 0
    file.seek(0)
    for chunk in file.chunks():
        digest.update(chunk)
        size += len(chunk)
    file.seek(0)
    return digest.hexdigest(), size


def _authorize_upload(user, operation):
    allowed = (
        is_admin(user)
        and user.is_active
        and visible_farms(user).filter(pk=operation.farm_id).exists()
    )
    if not allowed:
        raise PermissionDenied("You cannot upload to this survey.")


def _check_free_space(size):
    """Refuse uploads that would leave the media volume nearly full."""
    path = Path(settings.MEDIA_ROOT)
    while not path.exists():
        path = path.parent
    reserve = settings.MIN_FREE_DISK_MB * 1024 * 1024
    if shutil.disk_usage(path).free < size + reserve:
        logger.error("Upload refused: media volume is low on space.")
        raise UploadError("The server does not have enough storage space.")


def ingest_upload(user, operation, file, *, product=None, **fields):
    """Store an immutable original and register its provenance.

    ``fields`` are Product attributes (name, product_type, kind). ``product``
    lets the admin pass its own unsaved instance instead.
    """
    _authorize_upload(user, operation)
    if product is None:
        product = Product(**fields)
    metadata = validate_upload(
        file, product_type=product.product_type, kind=product.kind
    )
    _check_free_space(file.size)
    sha256, size = checksum(file)

    product.operation = operation
    product.uploaded_by = user
    product.file_size = size
    product.spatial_metadata = _json_safe(metadata)
    product.footprint = _footprint(metadata["wgs84_bounds"])
    epsg = metadata["epsg"]
    product.crs = f"EPSG:{epsg}" if epsg else "CUSTOM"
    if product.kind is None:
        product.kind = ProductKind.objects.filter(
            code=product.product_type
        ).first()
    _store_original(product, file, sha256, size)
    return product


def _store_original(product, file, sha256, size):
    """Write the file and its rows, leaving no orphan if anything fails."""
    field = product.output_file.field
    storage = product.output_file.storage
    # The name is fixed up front so a half-written file can be removed. The
    # extension is always .tif, whatever the client called it.
    name = field.generate_filename(product, "original.tif")
    try:
        product.output_file = storage.save(name, file)
        with transaction.atomic():
            product.save()
            _register_original(product, sha256, size)
    except BaseException:  # includes worker aborts (SystemExit)
        storage.delete(name)
        raise


def require_same_product(product, *assets):
    """Reject a reference to another product's asset."""
    for asset in assets:
        if asset is not None and asset.product_id != product.pk:
            raise ValidationError("The asset belongs to another product.")


def _register_original(product, sha256, size, method=""):
    """Version 1 of the original points at the stored file (no copy)."""
    asset, _ = ProductAsset.objects.get_or_create(
        product=product,
        role=ProductAsset.Role.ORIGINAL,
        variant="",
        version=1,
        defaults={
            "file": product.output_file.name,
            "sha256": sha256,
            "size": size,
            "method": method,
        },
    )
    if product.current_asset_id is None:
        require_same_product(product, asset)
        product.current_asset = asset
        product.save(update_fields=["current_asset"])
    return asset


def backfill_original_asset(product):
    """Register the original of a pre-asset product. Safe to repeat.

    Returns the new asset, or None when there is nothing to do. Raises
    FileNotFoundError when the stored original is missing.
    """
    if not product.output_file:
        return None
    if product.assets.filter(role=ProductAsset.Role.ORIGINAL).exists():
        return None
    if not product.output_file.storage.exists(product.output_file.name):
        raise FileNotFoundError(product.output_file.name)
    with product.output_file.open("rb") as stored:
        sha256, size = checksum(stored)
    with transaction.atomic():
        locked = Product.objects.select_for_update().get(pk=product.pk)
        return _register_original(locked, sha256, size, method="backfill")


@transaction.atomic
def withdraw_product(user, product, reason):
    """Hide a product from non-staff, recording who, when and why.

    Files and history are retained, so this is not erasure.
    """
    if not (is_admin(user) and user.is_active):
        raise PermissionDenied("Administrator access required.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("A reason is required.")
    product = Product.objects.select_for_update().get(pk=product.pk)
    if not product.is_withdrawn:
        product.withdrawn_at = timezone.now()
        product.withdrawn_by = user
        product.withdrawal_reason = reason
        product.save(update_fields=[
            "withdrawn_at", "withdrawn_by", "withdrawal_reason",
        ])
        logger.info("Product %s withdrawn by user %s", product.pk, user.pk)
    return product


def _referenced_files():
    from apps.analysis.models import Analysis

    sources = [
        (Product, "output_file"),
        (Product, "preview_file"),
        (ProductAsset, "file"),
        # Older analysis runs wrote their results beside originals.
        (Analysis, "result_file"),
    ]
    names = set()
    for model, field in sources:
        names.update(
            model.objects.values_list(field, flat=True).iterator()
        )
    return names


def find_orphaned_originals(min_age_hours=24):
    """Files in ``original/`` folders that no record points to.

    The age limit protects uploads that are still being registered.
    """
    root = Path(settings.MEDIA_ROOT)
    cutoff = time.time() - min_age_hours * 3600
    candidates = [
        path for path in root.glob("farms/*/operations/*/products/*/original/*")
        if path.is_file() and path.stat().st_mtime <= cutoff
    ]
    referenced = _referenced_files()
    return [
        path for path in candidates
        if path.relative_to(root).as_posix() not in referenced
    ]


def remove_files(paths):
    for path in paths:
        os.remove(path)

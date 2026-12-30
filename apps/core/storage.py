"""
Deterministic, UUID-based media paths (shared across apps).

Layout (relative to MEDIA_ROOT):

    farms/{farm_uuid}/
        boundary/
        operations/{operation_uuid}/
            flights/{flight_uuid}/raw/
            products/{product_uuid}/
                original/ preview/ analysis/

All paths are built from UUIDs. The only thing kept from a user-supplied
filename is its extension, and only when whitelisted, which avoids collisions
and path-traversal via crafted filenames.
"""
import os
import uuid

ALLOWED_EXTENSIONS = {
    ".tif", ".tiff", ".jpg", ".jpeg", ".png", ".webp", ".json", ".geojson",
    ".kml", ".zip", ".pdf", ".csv", ".las", ".laz",
}


def _safe_name(filename):
    """A fresh UUID name plus the whitelisted extension (else ``.bin``)."""
    extension = os.path.splitext(filename or "")[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        extension = ".bin"
    return f"{uuid.uuid4().hex}{extension}"


def farm_boundary_path(instance, filename):
    return f"farms/{instance.pk}/boundary/{_safe_name(filename)}"


def flight_image_path(instance, filename):
    # Flights are top-level (they can span several farms), so raw images are
    # keyed by the flight UUID, never a user-supplied or farm-derived path.
    return f"flights/{instance.flight.pk}/raw/{_safe_name(filename)}"


def product_dir(product):
    """Directory (relative to MEDIA_ROOT) for a catalog product's assets."""
    operation = product.operation
    farm = operation.farm
    return (
        f"farms/{farm.pk}/operations/{operation.pk}/"
        f"products/{product.pk}"
    )


def product_path(instance, filename):
    return f"{product_dir(instance)}/original/{_safe_name(filename)}"


def preview_path(instance, filename):
    return f"{product_dir(instance)}/preview/{_safe_name(filename)}"


def analysis_result_path(instance, filename):
    return f"{product_dir(instance.product)}/analysis/{_safe_name(filename)}"


def asset_path(instance, filename):
    return (
        f"{product_dir(instance.product)}/{instance.role}/"
        f"{_safe_name(filename)}"
    )

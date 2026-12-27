"""Flight-specific business logic (image ingestion + validation)."""
import logging
import os
import tempfile

import rasterio
from django.conf import settings
from django.db import connection
from django.db.models import Count, Prefetch
from PIL import Image

from apps.core.geospatial import metadata, vector

from .models import FlightImage

logger = logging.getLogger(__name__)


class ImageValidationError(Exception):
    pass


_TIFF_MAGIC = (b"II*\0", b"MM\0*", b"II+\0", b"MM\0+")
_IMAGE_MAGIC = {
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".tif": _TIFF_MAGIC,
    ".tiff": _TIFF_MAGIC,
}


def visible_flight_catalog(user):
    """Flights plus only the covered farms the current user may see."""
    from apps.core.access import visible_farms, visible_flights

    return visible_flights(user).prefetch_related(
        Prefetch(
            "farms",
            queryset=visible_farms(user),
            to_attr="visible_farms",
        )
    )


def flight_map_data(flights):
    """Return lightweight authorized flight records for the map sidebar."""
    return list(
        flights.annotate(image_total=Count("images", distinct=True))
        .only(
            "id",
            "name",
            "flight_date",
            "drone_model",
            "coverage_hectares",
            "coverage",
        )
    )


def flight_coverage_vector_tile(flight_ids, zoom, tile_x, tile_y):
    """Build one access-scoped MVT from visible flight footprints."""
    flight_ids = [str(flight_id) for flight_id in flight_ids]
    if not flight_ids:
        return b""

    sql = """
        WITH tile AS (
            SELECT ST_TileEnvelope(%s, %s, %s) AS bounds
        ), mvt_rows AS (
            SELECT
                flight.id::text AS id,
                flight.name,
                flight.status,
                flight.flight_date::text AS flight_date,
                flight.drone_model,
                flight.coverage_hectares,
                ST_AsMVTGeom(
                    ST_Transform(flight.coverage, 3857),
                    tile.bounds,
                    4096,
                    64,
                    true
                ) AS geom
            FROM flights_flight AS flight
            CROSS JOIN tile
            WHERE flight.id = ANY(%s::uuid[])
              AND flight.coverage IS NOT NULL
              AND ST_Intersects(
                  ST_Transform(flight.coverage, 3857), tile.bounds
              )
        )
        SELECT COALESCE(
            ST_AsMVT(mvt_rows, 'flights', 4096, 'geom'), ''::bytea
        )
        FROM mvt_rows
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [zoom, tile_x, tile_y, flight_ids])
        tile = cursor.fetchone()[0]
    return bytes(tile)


def flight_track_vector_tile(flight_ids, zoom, tile_x, tile_y):
    """Build MVT layers for ordered flight paths and their GPS samples."""
    flight_ids = [str(flight_id) for flight_id in flight_ids]
    if not flight_ids:
        return b""

    sql = """
        WITH tile AS (
            SELECT ST_TileEnvelope(%s, %s, %s) AS bounds
        ), paths AS (
            SELECT
                flight.id::text AS id,
                flight.name,
                ST_AsMVTGeom(
                    ST_Transform(
                        ST_MakeLine(point.location ORDER BY point.sequence),
                        3857
                    ),
                    tile.bounds, 4096, 64, true
                ) AS geom
            FROM flights_flight AS flight
            JOIN flights_flighttrackpoint AS point
              ON point.flight_id = flight.id
            CROSS JOIN tile
            WHERE flight.id = ANY(%s::uuid[])
            GROUP BY flight.id, flight.name, tile.bounds
            HAVING COUNT(point.id) >= 2
        ), points AS (
            SELECT
                point.id::text AS id,
                point.flight_id::text AS flight_id,
                point.sequence,
                point.altitude,
                point.captured_at::text AS captured_at,
                ST_AsMVTGeom(
                    ST_Transform(point.location, 3857),
                    tile.bounds, 4096, 64, true
                ) AS geom
            FROM flights_flighttrackpoint AS point
            CROSS JOIN tile
            WHERE point.flight_id = ANY(%s::uuid[])
              AND ST_Intersects(
                  ST_Transform(point.location, 3857), tile.bounds
              )
        )
        SELECT
            COALESCE(
                (SELECT ST_AsMVT(paths, 'flight_paths', 4096, 'geom')
                 FROM paths),
                ''::bytea
            )
            || COALESCE(
                (SELECT ST_AsMVT(points, 'flight_points', 4096, 'geom')
                 FROM points),
                ''::bytea
            )
    """
    with connection.cursor() as cursor:
        cursor.execute(
            sql, [zoom, tile_x, tile_y, flight_ids, flight_ids]
        )
        row = cursor.fetchone()
    return bytes(row[0]) if row and row[0] else b""


def apply_coverage_file(flight, uploaded_file):
    """Parse an uploaded footprint file and store it as the flight coverage.

    Writes the upload to a temp file (never trusting its name for a path),
    normalizes to WGS84, computes area and saves. Raises
    vector.BoundaryParseError on invalid input.
    """
    ext = os.path.splitext(uploaded_file.name)[1].lower()
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        for chunk in uploaded_file.chunks():
            tmp.write(chunk)
        tmp_path = tmp.name
    try:
        mp = vector.parse_boundary(tmp_path)
        flight.coverage = mp
        flight.coverage_hectares = round(vector.area_hectares(mp), 4)
        flight.save(update_fields=[
            "coverage", "coverage_hectares", "updated_at",
        ])
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
    return flight


def validate_image(uploaded_file):
    ext = os.path.splitext(uploaded_file.name)[1].lower()
    if ext not in settings.ALLOWED_IMAGE_EXTENSIONS:
        raise ImageValidationError(
            f"Unsupported image type '{ext}'. Allowed: "
            f"{', '.join(settings.ALLOWED_IMAGE_EXTENSIONS)}"
        )
    if uploaded_file.size > settings.MAX_UPLOAD_SIZE:
        raise ImageValidationError(
            f"{uploaded_file.name} exceeds the "
            f"{settings.MAX_UPLOAD_SIZE_MB} MB limit."
        )
    _check_image_content(uploaded_file, ext)


def _check_image_content(uploaded_file, ext):
    """Require non-empty content that really is the claimed image type."""
    if not uploaded_file.size:
        raise ImageValidationError(f"{uploaded_file.name} is empty.")
    invalid = f"{uploaded_file.name} is not a valid {ext} image."
    try:
        uploaded_file.seek(0)
        if not uploaded_file.read(8).startswith(_IMAGE_MAGIC.get(ext, ())):
            raise ImageValidationError(invalid)
        uploaded_file.seek(0)
        if ext in (".tif", ".tiff"):
            _open_geotiff_driver(uploaded_file)
        else:
            # MPO (multi-picture JPEG) is opened by the JPEG plugin.
            with Image.open(uploaded_file, formats=["JPEG", "PNG"]) as img:
                img.verify()
    except ImageValidationError:
        raise
    except Exception as exc:  # Pillow/GDAL raise many types on bad input
        raise ImageValidationError(invalid) from exc
    finally:
        uploaded_file.seek(0)


def _open_geotiff_driver(uploaded_file):
    """Open with GTiff only, so GDAL never auto-picks a driver (e.g. VRT)."""
    if hasattr(uploaded_file, "temporary_file_path"):
        path = uploaded_file.temporary_file_path()
        with rasterio.open(path, driver="GTiff"):
            return
    with rasterio.MemoryFile(uploaded_file.read()) as memory:
        with memory.open(driver="GTiff"):
            return


def add_images(flight, uploaded_files):
    """Validate and store multiple images for a flight.

    Returns (created, errors). EXIF is extracted after the file is on disk so
    large images are not held in memory.
    """
    created, errors = [], []
    for f in uploaded_files:
        try:
            validate_image(f)
        except ImageValidationError as exc:
            errors.append(str(exc))
            continue

        image = FlightImage(
            flight=flight,
            original_filename=os.path.basename(f.name),
            file_size=f.size,
        )
        image.image.save(os.path.basename(f.name), f, save=False)
        image.save()

        _attach_exif(image)
        created.append(image)
    return created, errors


def _attach_exif(image):
    try:
        meta = metadata.extract_image_metadata(image.image.path)
    except Exception as exc:
        logger.warning("EXIF extraction failed for %s: %s", image.pk, exc)
        return
    image.metadata = meta["metadata"]
    image.latitude = meta["latitude"]
    image.longitude = meta["longitude"]
    image.altitude = meta["altitude"]
    image.capture_timestamp = meta["capture_timestamp"]
    image.save(update_fields=[
        "metadata", "latitude", "longitude", "altitude", "capture_timestamp",
    ])

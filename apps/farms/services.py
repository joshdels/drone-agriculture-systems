"""Farm-specific business logic (boundary ingestion).

Views call this; it uses the shared vector primitives in
apps.core.geospatial.vector.
"""
import logging
import os
import tempfile

from django.core.exceptions import ValidationError
from django.db import connection
from django.db.models import Count, Q
from django.urls import reverse

from apps.core.deletion import delete_unless_protected
from apps.core.geospatial import vector

logger = logging.getLogger(__name__)


def _tree_counts(user):
    """Per-farm tree count annotations, limited to what the user may see."""
    from apps.core.access import visible_trees

    seen = Q(trees__in=visible_trees(user))
    return {
        "tree_count": Count("trees", filter=seen, distinct=True),
        "active_tree_count": Count(
            "trees", filter=seen & Q(trees__status="active"), distinct=True
        ),
        "inactive_tree_count": Count(
            "trees", filter=seen & Q(trees__status="inactive"), distinct=True
        ),
    }


def portfolio_dashboard_data(user, farms):
    """Serialize the visible farm portfolio for the server-rendered dashboard."""
    from apps.core.access import visible_flights

    farms = list(
        farms.annotate(
            operation_count=Count("operations", distinct=True),
            **_tree_counts(user),
        )
    )
    total_area = sum(farm.area_hectares or 0 for farm in farms)
    flight_count = visible_flights(user).count()
    return {
        "userName": user.get_short_name() or user.get_username(),
        "urls": {
            "overview": reverse("farms:list"),
            "farms": reverse("farms:list"),
            "addFarm": reverse("farms:create"),
            "flights": reverse("flights:list"),
        },
        "metrics": {
            "farms": len(farms),
            "area": f"{total_area:,.1f} ha",
            "surveys": sum(farm.operation_count for farm in farms),
            "flights": flight_count,
            "review": 0,
        },
        "farms": [
            {
                "name": farm.name,
                "location": farm.location or "Location not set",
                "crop": farm.crop_type or "Crop not set",
                "area": (
                    f"{farm.area_hectares:,.1f} ha"
                    if farm.area_hectares is not None
                    else "Area not set"
                ),
                "surveys": farm.operation_count,
                "trees": farm.tree_count,
                "activeTrees": farm.active_tree_count,
                "inactiveTrees": farm.inactive_tree_count,
                "status": "Boundary set" if farm.boundary else "Add boundary",
                "updated": farm.updated_at.strftime("%d %b %Y"),
                "url": farm.get_absolute_url(),
            }
            for farm in farms
        ],
    }


def portfolio_map_data(user, farms):
    """Return lightweight farm records for the portfolio map sidebar."""
    return list(
        farms.annotate(
            operation_count=Count("operations", distinct=True),
            **_tree_counts(user),
        )
        .only(
            "id",
            "name",
            "location",
            "crop_type",
            "area_hectares",
            "boundary",
        )
    )


def farm_tree_vector_tile(
    farm_ids, zoom, tile_x, tile_y, *, include_hidden=False
):
    """Build an authorized MVT containing current per-farm tree points.

    Trees sourced from a withdrawn, failed or quarantined product are left
    out unless ``include_hidden`` (staff only).
    """
    farm_ids = [str(farm_id) for farm_id in farm_ids]
    if not farm_ids:
        return b""

    sql = """
        WITH tile AS (
            SELECT ST_TileEnvelope(%s, %s, %s) AS bounds
        ), mvt_rows AS (
            SELECT
                tree.id::text AS id,
                tree.farm_id::text AS farm_id,
                tree.status,
                tree.current_version,
                ST_AsMVTGeom(
                    ST_Transform(tree.location, 3857),
                    tile.bounds,
                    4096,
                    64,
                    true
                ) AS geom
            FROM trees_tree AS tree
            CROSS JOIN tile
            WHERE tree.farm_id = ANY(%s::uuid[])
              AND ST_Intersects(
                  ST_Transform(tree.location, 3857), tile.bounds
              )
              AND (%s OR NOT EXISTS (
                  SELECT 1 FROM products_product AS product
                  WHERE product.id = tree.source_product_id
                    AND (
                        product.withdrawn_at IS NOT NULL
                        OR product.processing_status
                            IN ('failed', 'quarantined')
                    )
              ))
        )
        SELECT COALESCE(
            ST_AsMVT(mvt_rows, 'trees', 4096, 'geom'), ''::bytea
        )
        FROM mvt_rows
    """
    with connection.cursor() as cursor:
        cursor.execute(
            sql, [zoom, tile_x, tile_y, farm_ids, include_hidden]
        )
        tile = cursor.fetchone()[0]
    return bytes(tile)


def farm_boundary_vector_tile(farm_ids, zoom, tile_x, tile_y):
    """Build one tenant-scoped Mapbox Vector Tile from farm boundaries.

    PostGIS clips and simplifies the geometries for the requested tile. The
    caller supplies already-authorized farm IDs; this service never broadens
    that scope.
    """
    farm_ids = [str(farm_id) for farm_id in farm_ids]
    if not farm_ids:
        return b""

    sql = """
        WITH tile AS (
            SELECT ST_TileEnvelope(%s, %s, %s) AS bounds
        ), mvt_rows AS (
            SELECT
                farm.id::text AS id,
                farm.name,
                farm.crop_type,
                farm.area_hectares,
                ST_AsMVTGeom(
                    ST_Transform(farm.boundary, 3857),
                    tile.bounds,
                    4096,
                    64,
                    true
                ) AS geom
            FROM farms_farm AS farm
            CROSS JOIN tile
            WHERE farm.id = ANY(%s::uuid[])
              AND farm.boundary IS NOT NULL
              AND ST_Intersects(
                  ST_Transform(farm.boundary, 3857), tile.bounds
              )
        )
        SELECT COALESCE(
            ST_AsMVT(mvt_rows, 'farms', 4096, 'geom'), ''::bytea
        )
        FROM mvt_rows
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [zoom, tile_x, tile_y, farm_ids])
        tile = cursor.fetchone()[0]
    return bytes(tile)


def operations_with_product_counts(user, farm):
    """The farm's surveys, counting only products this user may see."""
    from apps.core.access import visible_products

    return farm.operations.annotate(
        product_count=Count(
            "products",
            filter=Q(products__in=visible_products(user)),
        )
    ).order_by("-operation_date", "name")


def check_organization_change(farm, organization):
    """A farm with imagery cannot be moved out of its organization.

    Assigning a first organization to a legacy farm stays allowed.
    """
    if farm._state.adding or farm.organization_id is None:
        return
    new_pk = organization.pk if organization else None
    if new_pk != farm.organization_id and farm_has_products(farm):
        raise ValidationError(
            "The organization cannot change once the farm has products."
        )


def farm_has_products(farm):
    from apps.products.models import Product

    return Product.objects.filter(operation__farm=farm).exists()


def delete_farm(farm):
    """Delete a farm, or raise DeletionBlocked while products exist."""
    delete_unless_protected(farm)


def apply_boundary_file(farm, uploaded_file):
    """Parse an uploaded boundary file and store it on the farm.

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
        farm.boundary = mp
        farm.area_hectares = round(vector.area_hectares(mp), 4)
        farm.save(update_fields=["boundary", "area_hectares", "updated_at"])
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
    return farm

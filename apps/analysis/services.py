"""Analysis orchestration for the analysis app.

Thin layer that runs a requested analysis against a Product using the shared
geospatial primitives in apps.core.geospatial, then persists statistics on a
new Analysis row. Prior runs and product originals are never overwritten.
"""
import logging
import os

from django.utils import timezone

from apps.core.geospatial import raster

from .models import Analysis

logger = logging.getLogger(__name__)

METHOD_VERSION = "2"


def run_analysis(product, analysis_type, name, parameters=None):
    """Run one analysis as a new Analysis row and return it."""
    analysis = Analysis.objects.create(
        product=product,
        analysis_type=analysis_type,
        name=name[:200],
        parameters={
            **(parameters or {}),
            "method_version": METHOD_VERSION,
            "source_file": product.output_file.name,
        },
        status=Analysis.Status.RUNNING,
    )
    try:
        handler = _HANDLERS.get(analysis_type)
        if handler is None:
            raise ValueError(f"No handler for {analysis_type}")
        analysis.statistics = handler(analysis)
        analysis.status = Analysis.Status.COMPLETED
        analysis.completed_at = timezone.now()
        analysis.save(update_fields=["statistics", "status", "completed_at"])
    except Exception as exc:
        logger.exception("Analysis %s failed", analysis.pk)
        analysis.status = Analysis.Status.FAILED
        analysis.error_message = str(exc)
        analysis.save(update_fields=["status", "error_message"])
    return analysis


def rerun_analysis(previous):
    """Repeat an earlier run, leaving the earlier row untouched."""
    return run_analysis(
        previous.product,
        previous.analysis_type,
        previous.name,
        previous.parameters,
    )


def _ortho_metadata(analysis):
    return raster.raster_metadata(analysis.product.output_file.path)


def _elevation(analysis):
    return raster.elevation_statistics(analysis.product.output_file.path)


def _slope(analysis):
    """Write slope into the product's analysis/ directory."""
    field = analysis.result_file.field
    name = field.generate_filename(analysis, "slope.tif")
    out_path = field.storage.path(name)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    try:
        raster.generate_slope(analysis.product.output_file.path, out_path)
        statistics = raster.elevation_statistics(out_path)
    except Exception:
        if os.path.exists(out_path):
            os.remove(out_path)
        raise
    analysis.result_file.name = name
    analysis.save(update_fields=["result_file"])
    statistics["units"] = "degrees"
    return statistics


_HANDLERS = {
    Analysis.Type.ORTHO_METADATA: _ortho_metadata,
    Analysis.Type.ELEVATION: _elevation,
    Analysis.Type.SLOPE: _slope,
}


def default_analyses_for_product(product):
    """(analysis_type, name) pairs that suit this product."""
    from apps.products.models import Product

    if product.product_type == Product.Type.ORTHOMOSAIC:
        return [(Analysis.Type.ORTHO_METADATA,
                 f"Orthomosaic metadata — {product.name}")]
    if product.product_type in {Product.Type.DSM, Product.Type.DTM}:
        return [(Analysis.Type.ELEVATION,
                 f"Elevation statistics — {product.name}")]
    return []

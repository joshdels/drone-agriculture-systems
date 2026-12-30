"""Raster inspection and analysis primitives (shared).

Paths (or file objects) in, data out: no database, no Django models. Only
the GTiff driver is ever used, so a crafted VRT or other container cannot
make GDAL read something else.
"""
import logging
import math
from contextlib import contextmanager

logger = logging.getLogger(__name__)

SLOPE_NODATA = -9999.0

# Limits that keep one request from exhausting memory.
MAX_RASTER_PIXELS = 2_000_000_000
MAX_BLOCK_PIXELS = 64_000_000  # GDAL decodes a whole block at once
MAX_BANDS = 32
# Side of the square window processed at a time.
WINDOW_SIZE = 1024

# Projected CRSs whose "metres" are too distorted to measure slope in.
_DISTORTED_EPSG = {3857}


class RasterError(ValueError):
    """The raster cannot be processed correctly."""


def _check_size(width, height):
    if width * height > MAX_RASTER_PIXELS:
        raise RasterError("The raster is too large to process.")


def _windows(width, height):
    """(row, col, rows, cols) tiles covering a grid."""
    for row in range(0, height, WINDOW_SIZE):
        for col in range(0, width, WINDOW_SIZE):
            yield (
                row,
                col,
                min(WINDOW_SIZE, height - row),
                min(WINDOW_SIZE, width - col),
            )


def open_raster(source):
    """Open a GeoTIFF for reading with the GTiff driver only."""
    import rasterio

    return rasterio.open(source, driver="GTiff")


def raster_metadata(source):
    """Basic metadata for any GeoTIFF: dimensions, CRS, resolution, bounds."""
    with open_raster(source) as ds:
        return dataset_metadata(ds)


def dataset_metadata(ds):
    """Metadata of an already-open dataset."""
    bounds = ds.bounds
    res = ds.res
    return {
        "width": ds.width,
        "height": ds.height,
        "band_count": ds.count,
        "data_band_count": _data_band_count(ds),
        "crs": str(ds.crs) if ds.crs else "",
        "epsg": ds.crs.to_epsg() if ds.crs else None,
        "pixel_size_x": abs(res[0]),
        "pixel_size_y": abs(res[1]),
        "block_pixels": max(
            (rows * cols for rows, cols in ds.block_shapes), default=0
        ),
        "bounds": {
            "left": bounds.left,
            "bottom": bounds.bottom,
            "right": bounds.right,
            "top": bounds.top,
        },
        "nodata": ds.nodata,
        "dtype": ds.dtypes[0] if ds.dtypes else "",
    }


def _data_band_count(ds):
    """Bands that carry measurements (everything but alpha)."""
    from rasterio.enums import ColorInterp

    return sum(colour != ColorInterp.alpha for colour in ds.colorinterp)


def wgs84_bounds(ds):
    """[west, south, east, north] in EPSG:4326 of a georeferenced raster.

    Only the bounds are transformed; the source is never reprojected.
    """
    from rasterio.crs import CRS
    from rasterio.warp import transform_bounds

    transform = ds.transform
    if (
        transform.is_identity
        or not all(math.isfinite(value) for value in transform)
        or transform.determinant == 0
    ):
        raise RasterError("The GeoTIFF has no usable georeferencing.")
    try:
        west, south, east, north = transform_bounds(
            ds.crs, CRS.from_epsg(4326), *ds.bounds
        )
    except Exception as exc:
        raise RasterError("The raster cannot be located on Earth.") from exc
    # Comparisons are False for NaN and infinity, so they fail too.
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise RasterError("The raster's bounds are not on Earth.")
    return [west, south, east, north]


def read_all_pixels(ds):
    """Decode every pixel, window by window, to catch truncated data.

    Raises the underlying GDAL error when a block cannot be read.
    """
    from rasterio.windows import Window

    for row, col, rows, cols in _windows(ds.width, ds.height):
        ds.read(window=Window(col, row, cols, rows))


def elevation_statistics(path):
    """Min/max/mean/range for a single-band elevation raster (DSM/DTM).

    NoData is masked out. Read window by window, so memory stays bounded.
    """
    import numpy as np
    from rasterio.windows import Window

    vmin, vmax, total, count = math.inf, -math.inf, 0.0, 0
    with open_raster(path) as ds:
        _check_size(ds.width, ds.height)
        for row, col, rows, cols in _windows(ds.width, ds.height):
            band = np.ma.masked_invalid(
                ds.read(1, window=Window(col, row, cols, rows), masked=True)
            )
            if band.count() == 0:
                continue
            vmin = min(vmin, float(band.min()))
            vmax = max(vmax, float(band.max()))
            total += float(band.sum(dtype="float64"))
            count += int(band.count())
    if count == 0:
        return {"valid_pixels": 0}
    return {
        "min": round(vmin, 3),
        "max": round(vmax, 3),
        "mean": round(total / count, 3),
        "range": round(vmax - vmin, 3),
        "valid_pixels": count,
        "units": "metres (assumed)",
    }


def _is_metric(crs):
    if not crs.is_projected or crs.to_epsg() in _DISTORTED_EPSG:
        return False
    return math.isclose(crs.linear_units_factor[1], 1.0)


def _utm_crs(ds):
    """UTM zone at the raster centre: the metric basis for reprojection."""
    from rasterio.crs import CRS
    from rasterio.warp import transform_bounds

    try:
        west, south, east, north = transform_bounds(
            ds.crs, CRS.from_epsg(4326), *ds.bounds
        )
    except Exception as exc:
        raise RasterError(
            "No metric reprojection basis: bounds cannot be located."
        ) from exc
    lon, lat = (west + east) / 2, (south + north) / 2
    if not (-180 <= lon <= 180 and -80 <= lat <= 84):
        raise RasterError(
            "No metric reprojection basis: raster centre is outside UTM."
        )
    zone = min(int((lon + 180) // 6) + 1, 60)
    return CRS.from_epsg((32600 if lat >= 0 else 32700) + zone)


@contextmanager
def _metric_view(ds):
    """Yield the dataset on a north-up grid measured in metres.

    Already-metric, north-up rasters are used as they are. Anything else is
    viewed through a warp into UTM; the source file is never modified.
    """
    import numpy as np
    from rasterio.vrt import WarpedVRT
    from rasterio.warp import Resampling, calculate_default_transform

    if not ds.crs:
        raise RasterError("Slope needs a CRS; this raster has none.")
    north_up = ds.transform.b == 0 and ds.transform.d == 0
    if _is_metric(ds.crs) and north_up:
        yield ds
        return

    crs = _utm_crs(ds)
    transform, width, height = calculate_default_transform(
        ds.crs, crs, ds.width, ds.height, *ds.bounds
    )
    _check_size(width, height)
    with WarpedVRT(
        ds,
        crs=crs,
        transform=transform,
        width=width,
        height=height,
        nodata=np.nan,
        dtype="float32",
        resampling=Resampling.bilinear,
    ) as warped:
        yield warped


def _window_slope(view, row, col, rows, cols):
    """Slope of one window, read with a 1-pixel border so tiles join."""
    import numpy as np
    from rasterio.windows import Window

    top, left = max(row - 1, 0), max(col - 1, 0)
    bottom = min(row + rows + 1, view.height)
    right = min(col + cols + 1, view.width)
    band = view.read(
        1,
        window=Window(left, top, right - left, bottom - top),
        masked=True,
    )
    elev = np.ma.filled(band.astype("float32"), np.nan)

    # Axis 0 is rows (y spacing), axis 1 is columns (x spacing).
    dzdy, dzdx = np.gradient(
        elev, abs(view.transform.e), abs(view.transform.a)
    )
    slope = np.degrees(np.arctan(np.hypot(dzdx, dzdy))).astype("float32")
    slope[np.isnan(elev) | np.isnan(slope)] = SLOPE_NODATA
    return slope[row - top:row - top + rows, col - left:col - left + cols]


def generate_slope(dem_path, out_path):
    """Write a slope raster (degrees) derived from a DEM. Returns out_path.

    Elevation units are assumed to be metres. Pixels that are nodata, or
    whose gradient touches nodata, are written as nodata. Processed window by
    window, so memory does not grow with the raster.
    """
    import rasterio
    from rasterio.windows import Window

    with open_raster(dem_path) as ds:
        _check_size(ds.width, ds.height)
        with _metric_view(ds) as view:
            width, height = view.width, view.height
            # A window 1 pixel wide or tall would have no gradient.
            if min(width, height) < 2:
                raise RasterError("Slope needs at least a 2 x 2 raster.")
            profile = {
                "driver": "GTiff",
                "height": height,
                "width": width,
                "count": 1,
                "dtype": "float32",
                "crs": view.crs,
                "transform": view.transform,
                "nodata": SLOPE_NODATA,
                "compress": "deflate",
                "BIGTIFF": "IF_SAFER",
            }
            with rasterio.open(out_path, "w", **profile) as dst:
                for row, col, rows, cols in _windows(width, height):
                    dst.write(
                        _window_slope(view, row, col, rows, cols),
                        1,
                        window=Window(col, row, cols, rows),
                    )
    return out_path


def _display_indexes(ds):
    """Band indexes to draw: true RGB if declared, else one grey band."""
    from rasterio.enums import ColorInterp

    by_colour = {
        colour: index for index, colour in enumerate(ds.colorinterp, 1)
    }
    rgb = (ColorInterp.red, ColorInterp.green, ColorInterp.blue)
    if all(colour in by_colour for colour in rgb):
        return [by_colour[colour] for colour in rgb]
    data_bands = [
        index for index, colour in enumerate(ds.colorinterp, 1)
        if colour != ColorInterp.alpha
    ]
    return data_bands[:1] or [1]


def _stretch_to_bytes(band, valid):
    """2-98 percentile stretch computed from valid pixels only."""
    import numpy as np

    out = np.zeros(band.shape, dtype="float32")
    if valid.any():
        lo, hi = np.percentile(band[valid], [2, 98])
        if hi > lo:
            out[valid] = (band[valid] - lo) / (hi - lo) * 255
        else:
            out[valid] = band[valid]
    return np.clip(out, 0, 255).astype("uint8")


def generate_preview(path, out_path, max_size=1024):
    """Write a lightweight downsampled PNG preview of a raster.

    Reads a decimated view so memory stays bounded regardless of source size.
    Nodata is transparent. Bands are only shown as colour when the file
    declares red, green and blue; otherwise one band is shown in grey.
    """
    import numpy as np
    from PIL import Image
    from rasterio.enums import Resampling

    with open_raster(path) as ds:
        _check_size(ds.width, ds.height)
        scale = min(max_size / ds.width, max_size / ds.height, 1.0)
        out_w = max(int(ds.width * scale), 1)
        out_h = max(int(ds.height * scale), 1)
        indexes = _display_indexes(ds)
        data = ds.read(
            indexes=indexes,
            out_shape=(len(indexes), out_h, out_w),
            resampling=Resampling.average,
            masked=True,
        )

    values = data.data.astype("float32")
    missing = np.ma.getmaskarray(data) | ~np.isfinite(values)
    # A pixel is transparent only when every shown band lacks data.
    valid = ~missing.all(axis=0)
    channels = [_stretch_to_bytes(band, valid & np.isfinite(band))
                for band in values]
    channels.append(np.where(valid, 255, 0).astype("uint8"))
    mode = "LA" if len(channels) == 2 else "RGBA"
    Image.fromarray(np.dstack(channels), mode=mode).save(
        out_path, format="PNG"
    )
    return out_path

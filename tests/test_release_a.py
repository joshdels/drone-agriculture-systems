"""Release A: raster correctness, write holes, provenance, QC records."""
import hashlib
from decimal import Decimal

import numpy as np
import pytest
import rasterio
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from PIL import Image
from rasterio.transform import from_origin

from apps.accounts.models import Organization
from apps.analysis.models import Analysis
from apps.analysis.services import run_analysis
from apps.core.geospatial import raster
from apps.core.services import update_gis_settings
from apps.products.models import Product, ProductAsset
from apps.products.services import UploadError, ingest_upload
from apps.qc.models import AppendOnlyError, QCReview
from apps.qc.services import grant_assignment, revoke_assignment


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def staff(django_user_model):
    return django_user_model.objects.create_user(
        username="staff", password="pw12345!", is_staff=True
    )


def _write(path, data, crs="EPSG:32651", transform=None, **extra):
    data = data if data.ndim == 3 else data[np.newaxis]
    with rasterio.open(
        path, "w", driver="GTiff", count=data.shape[0],
        height=data.shape[1], width=data.shape[2], dtype=data.dtype,
        crs=crs, transform=transform or from_origin(500000, 1600000, 1, 1),
        **extra,
    ) as dataset:
        dataset.write(data)
    return path


def _tiff_bytes(tmp_path):
    path = _write(tmp_path / "dem.tif", np.ones((4, 4), dtype="float32"))
    return path.read_bytes()


# ---- Raster primitives (no database) ----


def test_slope_uses_each_axis_spacing(tmp_path):
    # 1 m rise per 2 m east; rows are 10 m apart and level.
    data = np.tile(np.arange(5, dtype="float32"), (5, 1))
    source = _write(
        tmp_path / "dem.tif", data,
        transform=from_origin(500000, 1600000, 2, 10),
    )

    raster.generate_slope(source, tmp_path / "slope.tif")

    with rasterio.open(tmp_path / "slope.tif") as result:
        assert result.read(1) == pytest.approx(26.565, abs=0.01)


def test_slope_reprojects_geographic_dem_and_masks_nodata(tmp_path):
    data = np.full((20, 20), 50, dtype="float32")
    data[8:12, 8:12] = -9999
    source = _write(
        tmp_path / "dem.tif", data, crs="EPSG:4326",
        transform=from_origin(121, 15, 0.0001, 0.0001), nodata=-9999,
    )

    raster.generate_slope(source, tmp_path / "slope.tif")

    with rasterio.open(tmp_path / "slope.tif") as result:
        assert result.crs.to_epsg() == 32651
        slope = result.read(1, masked=True)
        assert slope.mask.any()
        assert slope.max() == pytest.approx(0, abs=1e-3)


def test_slope_refuses_dem_without_crs(tmp_path):
    source = _write(tmp_path / "dem.tif", np.ones((4, 4)), crs=None)

    with pytest.raises(raster.RasterError):
        raster.generate_slope(source, tmp_path / "slope.tif")


@pytest.mark.parametrize("bands", [1, 2])
def test_preview_handles_few_bands_and_nodata(tmp_path, bands):
    data = np.full((bands, 8, 8), 100, dtype="uint8")
    data[:, 0, 0] = 0
    source = _write(tmp_path / "in.tif", data, nodata=0)

    raster.generate_preview(source, tmp_path / "out.png")

    image = Image.open(tmp_path / "out.png")
    assert image.mode == "LA"
    assert image.getpixel((0, 0))[1] == 0
    assert image.getpixel((4, 4))[1] == 255


# ---- Ingestion and provenance ----


@pytest.mark.django_db
def test_ingest_records_provenance(staff, operation, tmp_path):
    content = _tiff_bytes(tmp_path)

    product = ingest_upload(
        staff, operation, SimpleUploadedFile("My Farm.tif", content),
        name="DSM", product_type=Product.Type.DSM,
    )

    asset = product.current_asset
    assert asset.role == ProductAsset.Role.ORIGINAL
    assert asset.sha256 == hashlib.sha256(content).hexdigest()
    assert asset.size == product.file_size == len(content)
    assert asset.file.name == product.output_file.name
    assert "My Farm" not in product.output_file.name
    assert product.uploaded_by == staff
    assert product.crs == "EPSG:32651"


@pytest.mark.django_db
@pytest.mark.parametrize("content", [b"", b"not a tiff", b"II*\0 garbage"])
def test_ingest_rejects_bad_files(staff, operation, content):
    with pytest.raises(UploadError):
        ingest_upload(
            staff, operation, SimpleUploadedFile("a.tif", content), name="a"
        )
    assert not Product.objects.exists()


@pytest.mark.django_db
def test_ingest_enforces_size_and_staff(
    staff, user, operation, tmp_path, settings
):
    content = _tiff_bytes(tmp_path)
    with pytest.raises(PermissionDenied):
        ingest_upload(
            user, operation, SimpleUploadedFile("a.tif", content), name="a"
        )
    settings.MAX_PRODUCT_UPLOAD_SIZE = 10
    with pytest.raises(UploadError):
        ingest_upload(
            staff, operation, SimpleUploadedFile("a.tif", content), name="a"
        )


@pytest.mark.django_db
def test_upload_view_is_staff_only(
    client, staff, user, operation, tmp_path
):
    url = reverse("products:upload", args=[operation.pk])
    client.force_login(user)
    assert client.get(url).status_code == 403

    client.force_login(staff)
    assert client.get(url).status_code == 200
    response = client.post(url, {
        "name": "Ortho",
        "product_type": Product.Type.ORTHOMOSAIC,
        "file": SimpleUploadedFile("o.tif", _tiff_bytes(tmp_path)),
    })
    assert response.status_code == 302
    assert Product.objects.get().uploaded_by == staff


@pytest.mark.django_db
def test_backfill_is_idempotent(operation):
    product = Product.objects.create(
        operation=operation, name="old",
        output_file=SimpleUploadedFile("old.tif", b"old bytes"),
    )

    call_command("backfill_assets")
    call_command("backfill_assets")

    asset = product.assets.get()
    assert asset.sha256 == hashlib.sha256(b"old bytes").hexdigest()


# ---- Write holes and deletion ----


@pytest.fixture
def product(staff, operation, tmp_path):
    return ingest_upload(
        staff, operation,
        SimpleUploadedFile("d.tif", _tiff_bytes(tmp_path)),
        name="DSM", product_type=Product.Type.DSM,
    )


@pytest.mark.django_db
def test_api_cannot_delete_or_rewrite_product(client, staff, product):
    client.force_login(staff)
    url = f"/api/products/{product.pk}/"
    original = product.output_file.name

    assert client.delete(url).status_code == 405
    response = client.patch(
        url,
        {"crs": "EPSG:1", "file_size": 1, "review_status": "approved"},
        content_type="application/json",
    )

    assert response.status_code == 200
    product.refresh_from_db()
    assert product.crs == "EPSG:32651"
    assert product.review_status == Product.ReviewStatus.NOT_SUBMITTED
    assert product.output_file.name == original


@pytest.mark.django_db
def test_each_analysis_run_is_new_and_outside_original(product):
    first = run_analysis(product, Analysis.Type.SLOPE, "Slope")
    second = run_analysis(product, Analysis.Type.SLOPE, "Slope")

    assert first.pk != second.pk
    assert first.status == Analysis.Status.COMPLETED, first.error_message
    assert "/analysis/" in first.result_file.name
    assert first.result_file.name != second.result_file.name


@pytest.mark.django_db
@pytest.mark.parametrize("target", ["farm", "operation"])
def test_delete_is_refused_while_products_exist(
    client, staff, farm, operation, product, target
):
    record = farm if target == "farm" else operation
    client.force_login(staff)
    url = reverse(f"{target}s:delete", args=[record.pk])
    api = "farms" if target == "farm" else "surveys"

    assert b"cannot be deleted" in client.get(url).content
    assert client.post(url).status_code == 302
    assert client.delete(f"/api/{api}/{record.pk}/").status_code == 409
    assert type(record).objects.filter(pk=record.pk).exists()


# ---- QC records and GIS settings ----


@pytest.mark.django_db
def test_qc_assignment_is_staff_only_and_revocable(staff, user):
    organization = Organization.objects.create(name="Org")
    with pytest.raises(ValidationError):
        grant_assignment(
            granted_by=staff, user=user, stage="qc1",
            organization=organization,
        )

    first = grant_assignment(
        granted_by=staff, user=staff, stage="qc1", organization=organization
    )
    revoked = revoke_assignment(revoked_by=staff, assignment=first)
    second = grant_assignment(
        granted_by=staff, user=staff, stage="qc1", organization=organization
    )

    assert revoked.revoked_by == staff and revoked.revoked_at
    assert second.pk != first.pk


@pytest.mark.django_db
def test_qc_review_is_append_only(staff, product):
    review = QCReview.objects.create(
        product=product, asset=product.current_asset,
        sha256=product.current_asset.sha256, stage="qc1", round=1,
        reviewer=staff, decision=QCReview.Decision.APPROVED,
        checklist_version="1",
    )

    with pytest.raises(AppendOnlyError):
        review.save()
    with pytest.raises(AppendOnlyError):
        review.delete()
    with pytest.raises(AppendOnlyError):
        QCReview.objects.update(notes="x")
    with pytest.raises(AppendOnlyError):
        QCReview.objects.all().delete()


@pytest.mark.django_db
def test_gis_settings_default_and_range(staff):
    record = update_gis_settings(
        staff, clip_margin_value=Decimal("15"), clip_margin_unit="m"
    )
    assert record.clip_margin_value == 15

    with pytest.raises(ValidationError):
        update_gis_settings(
            staff, clip_margin_value=Decimal("101"), clip_margin_unit="m"
        )

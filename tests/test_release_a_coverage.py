"""Release A: constraints, write holes, deletion and raster edge cases."""
from decimal import Decimal

import numpy as np
import pytest
import rasterio
from django.contrib.admin.sites import site
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.urls import reverse
from PIL import Image
from rasterio.transform import from_origin

from apps.accounts.management.commands import seed_demo_data
from apps.accounts.models import Organization
from apps.analysis.models import Analysis
from apps.analysis.services import run_analysis
from apps.core.geospatial import raster
from apps.core.models import GISSettings
from apps.core.services import get_gis_settings, update_gis_settings
from apps.farms.models import Farm
from apps.operations.models import Operation
from apps.products.models import (
    BandDeclaration,
    CheckResult,
    ProcessingRequest,
    Product,
    ProductAsset,
    RequestedProduct,
    ValidationRun,
)
from apps.products import services
from apps.products.services import UploadError, ingest_upload
from apps.qc.models import QCAssignment, QCReview
from apps.qc.services import grant_assignment


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def staff(django_user_model):
    return django_user_model.objects.create_superuser(
        username="staff", password="pw12345!"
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


@pytest.fixture
def tiff(tmp_path):
    return _write(
        tmp_path / "dem.tif", np.ones((4, 4), dtype="float32")
    ).read_bytes()


def _upload(content, name="d.tif"):
    return SimpleUploadedFile(name, content)


@pytest.fixture
def product(staff, operation, tiff):
    return ingest_upload(
        staff, operation, _upload(tiff),
        name="DSM", product_type=Product.Type.DSM,
    )


def _stored_files(root):
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


# ---- Raster ----


def test_slope_uses_row_spacing_for_north_south_gradient(tmp_path):
    data = np.tile(np.arange(5, dtype="float32")[:, None], (1, 5))
    source = _write(
        tmp_path / "dem.tif", data,
        transform=from_origin(500000, 1600000, 10, 2),
    )

    raster.generate_slope(source, tmp_path / "slope.tif")

    with rasterio.open(tmp_path / "slope.tif") as result:
        assert result.read(1) == pytest.approx(26.565, abs=0.01)


def test_slope_masks_nodata_and_its_neighbours_without_reprojection(tmp_path):
    data = np.full((6, 6), 10, dtype="float32")
    data[2, 2] = -9999
    source = _write(tmp_path / "dem.tif", data, nodata=-9999)
    before = source.read_bytes()

    raster.generate_slope(source, tmp_path / "slope.tif")

    with rasterio.open(tmp_path / "slope.tif") as result:
        slope = result.read(1, masked=True)
        assert slope.mask[2, 2] and slope.mask[2, 3] and slope.mask[1, 2]
        assert slope.compressed() == pytest.approx(0)
    assert source.read_bytes() == before


@pytest.mark.parametrize("crs,origin,size", [
    ("EPSG:3857", (13470000, 1600000), 10),
    ("EPSG:2227", (6000000, 2100000), 30),  # US survey feet
])
def test_slope_reprojects_non_metric_projections(tmp_path, crs, origin, size):
    source = _write(
        tmp_path / "dem.tif", np.ones((10, 10), dtype="float32"),
        crs=crs, transform=from_origin(*origin, size, size),
    )

    raster.generate_slope(source, tmp_path / "slope.tif")

    with rasterio.open(tmp_path / "slope.tif") as result:
        assert 32601 <= result.crs.to_epsg() <= 32760


def test_slope_refuses_centre_outside_utm(tmp_path):
    source = _write(
        tmp_path / "dem.tif", np.ones((4, 4)), crs="EPSG:4326",
        transform=from_origin(10, 89, 0.001, 0.001),
    )

    with pytest.raises(raster.RasterError):
        raster.generate_slope(source, tmp_path / "slope.tif")


def test_three_band_preview_is_rgba_with_transparent_nodata(tmp_path):
    data = np.stack([np.full((8, 8), v, dtype="uint8") for v in (200, 90, 40)])
    data[:, 0, 0] = 0
    source = _write(tmp_path / "rgb.tif", data, nodata=0, photometric="RGB")

    raster.generate_preview(source, tmp_path / "out.png")

    image = Image.open(tmp_path / "out.png")
    assert image.mode == "RGBA"
    assert image.getpixel((0, 0))[3] == 0
    assert image.getpixel((4, 4)) == (200, 90, 40, 255)


def test_preview_of_float_raster_with_nan(tmp_path):
    data = np.arange(64, dtype="float32").reshape(8, 8)
    data[0, 0] = np.nan
    source = _write(tmp_path / "f.tif", data)

    raster.generate_preview(source, tmp_path / "out.png")

    image = Image.open(tmp_path / "out.png")
    assert image.getpixel((0, 0))[1] == 0
    assert image.getpixel((7, 7)) == (255, 255)


# ---- Upload service ----


def test_default_product_size_cap_is_500_mb(settings):
    assert settings.MAX_PRODUCT_UPLOAD_SIZE_MB == 500
    assert settings.MAX_PRODUCT_UPLOAD_SIZE == 500 * 1024 * 1024


@pytest.mark.django_db
def test_upload_at_exact_limit_is_accepted(
    staff, operation, tiff, settings
):
    settings.MAX_PRODUCT_UPLOAD_SIZE = len(tiff)

    product = ingest_upload(staff, operation, _upload(tiff), name="a")

    assert product.file_size == len(tiff)


@pytest.mark.django_db
def test_failed_registration_leaves_no_row_or_file(
    staff, operation, tiff, media_root, monkeypatch
):
    def boom(*args):
        raise RuntimeError("db down")

    monkeypatch.setattr(services, "_register_original", boom)

    with pytest.raises(RuntimeError):
        ingest_upload(staff, operation, _upload(tiff), name="a")

    assert not Product.objects.exists()
    assert not _stored_files(media_root)


@pytest.mark.django_db
def test_backfill_reports_missing_original_and_continues(operation, capsys):
    Product.objects.create(
        operation=operation, name="gone", output_file="farms/nope.tif"
    )
    kept = Product.objects.create(
        operation=operation, name="kept", output_file=_upload(b"x", "k.tif")
    )

    call_command("backfill_assets")

    assert "1 failed" in capsys.readouterr().out
    assert kept.assets.count() == 1
    assert ProductAsset.objects.count() == 1


@pytest.mark.django_db
def test_seed_rasters_pass_the_geotiff_check(monkeypatch, settings):
    settings.DEBUG = True
    monkeypatch.setattr(
        seed_demo_data.Command, "_geotiff",
        lambda *args: (b"not a tiff", [0, 0, 1, 1]),
    )

    with pytest.raises(UploadError):
        call_command("seed_demo_data")


# ---- API write holes ----


def _api_data(operation, content):
    return {
        "operation": str(operation.pk),
        "name": "Ortho",
        "product_type": "orthomosaic",
        "output_file": _upload(content, "o.tif"),
    }


@pytest.mark.django_db
def test_api_create_ignores_server_managed_fields(
    client, staff, operation, tiff
):
    client.force_login(staff)
    data = _api_data(operation, tiff)
    data.update({
        "crs": "EPSG:1", "file_size": 1, "review_status": "approved",
        "review_round": 9, "processing_status": "ready",
        "spatial_metadata": '{"evil": true}',
        "preview_file": _upload(b"<svg/>", "p.png"),
        "uploaded_by": 999,
    })

    response = client.post("/api/products/", data)

    assert response.status_code == 201, response.content
    product = Product.objects.get()
    assert product.crs == "EPSG:32651"
    assert product.file_size == len(tiff)
    assert "evil" not in product.spatial_metadata
    assert product.review_status == Product.ReviewStatus.NOT_SUBMITTED
    assert product.processing_status == Product.ProcessingStatus.UPLOADED
    assert product.review_round == 0
    assert not product.preview_file
    assert product.uploaded_by == staff
    assert product.current_asset.sha256
    assert "output_file" not in response.json()
    assert "uploaded_by" not in response.json()


@pytest.mark.django_db
def test_api_rejects_non_geotiff(client, staff, operation, media_root):
    client.force_login(staff)

    response = client.post(
        "/api/products/", _api_data(operation, b"\x89PNG not a tiff")
    )

    assert response.status_code == 400
    assert "output_file" in response.json()
    assert not Product.objects.exists()
    assert not _stored_files(media_root)


@pytest.mark.django_db
def test_api_upload_denied_to_non_staff_of_another_tenant(
    client, user, other_user, operation, tiff
):
    client.force_login(other_user)

    response = client.post("/api/products/", _api_data(operation, tiff))

    assert response.status_code == 403
    assert not Product.objects.exists()


@pytest.mark.django_db
def test_api_cannot_replace_file_or_move_product(
    client, staff, farm, product, tiff
):
    from django.test.client import (
        BOUNDARY, MULTIPART_CONTENT, encode_multipart,
    )

    client.force_login(staff)
    url = f"/api/products/{product.pk}/"
    original = product.output_file.name
    other = Operation.objects.create(farm=farm, name="Survey 2")

    replaced = client.patch(
        url,
        encode_multipart(BOUNDARY, {"output_file": _upload(tiff)}),
        content_type=MULTIPART_CONTENT,
    )
    moved = client.patch(
        url, {"operation": str(other.pk)}, content_type="application/json"
    )
    renamed = client.put(
        url,
        {"operation": str(product.operation_id), "name": "New",
         "product_type": "dsm"},
        content_type="application/json",
    )

    assert replaced.status_code == 400
    assert moved.status_code == 400
    assert renamed.status_code == 200, renamed.content
    product.refresh_from_db()
    assert product.output_file.name == original
    assert product.operation_id != other.pk


# ---- Admin write holes ----


def _admin_add(client, operation, content):
    return client.post(reverse("admin:products_product_add"), {
        "operation": str(operation.pk),
        "name": "Admin",
        "product_type": "dsm",
        "output_file": _upload(content, "a.tif"),
    })


@pytest.mark.django_db
def test_admin_add_goes_through_ingest(client, staff, operation, tiff):
    client.force_login(staff)

    assert _admin_add(client, operation, tiff).status_code == 302

    product = Product.objects.get()
    assert product.uploaded_by == staff
    assert product.current_asset.sha256


@pytest.mark.django_db
def test_admin_add_rejects_non_geotiff(client, staff, operation):
    client.force_login(staff)

    response = _admin_add(client, operation, b"junk")

    assert response.status_code == 200
    assert b"Only GeoTIFF files are accepted." in response.content
    assert not Product.objects.exists()


@pytest.mark.django_db
def test_admin_file_is_readonly_and_delete_forbidden(rf, staff, product):
    request = rf.get("/")
    request.user = staff
    model_admin = site.get_model_admin(Product)

    readonly = model_admin.get_readonly_fields(request, product)

    assert {"output_file", "operation", "uploaded_by"} <= set(readonly)
    assert not model_admin.has_delete_permission(request, product)


@pytest.mark.django_db
@pytest.mark.parametrize("target", ["farm", "operation"])
def test_admin_delete_is_refused_while_products_exist(
    client, staff, farm, operation, product, target
):
    record = farm if target == "farm" else operation
    opts = record._meta
    client.force_login(staff)
    url = reverse(
        f"admin:{opts.app_label}_{opts.model_name}_delete", args=[record.pk]
    )

    response = client.post(url, {"post": "yes"})

    assert response.status_code in {200, 403}
    assert type(record).objects.filter(pk=record.pk).exists()


# ---- PROTECT ----


@pytest.mark.django_db
def test_model_deletes_are_protected(product, farm, operation, staff):
    run_analysis(product, Analysis.Type.ELEVATION, "Elevation")

    for record in (product, operation, farm, staff):
        with pytest.raises(ProtectedError), transaction.atomic():
            record.delete()

    assert Analysis.objects.count() == 1
    assert ProductAsset.objects.count() == 1


@pytest.mark.django_db
def test_farm_and_survey_without_products_still_delete(
    client, staff, farm, operation
):
    client.force_login(staff)

    response = client.delete(f"/api/surveys/{operation.pk}/")
    assert response.status_code == 204
    assert client.delete(f"/api/farms/{farm.pk}/").status_code == 204
    assert not Farm.objects.exists()


@pytest.mark.django_db
def test_organization_with_qc_history_returns_409(client, staff):
    organization = Organization.objects.create(name="Org")
    grant_assignment(
        granted_by=staff, user=staff, stage="qc1", organization=organization
    )
    client.force_login(staff)

    response = client.delete(f"/api/organizations/{organization.pk}/")

    assert response.status_code == 409
    assert Organization.objects.filter(pk=organization.pk).exists()


# ---- Analysis provenance ----


@pytest.mark.django_db
def test_rerun_view_keeps_prior_row_and_original(client, staff, product):
    with product.output_file.open("rb") as stored:
        before = stored.read()
    first = run_analysis(product, Analysis.Type.SLOPE, "Slope")
    first_file = first.result_file.name
    client.force_login(staff)

    response = client.post(reverse("analysis:run", args=[first.pk]))

    assert response.status_code == 302
    assert Analysis.objects.count() == 2
    first.refresh_from_db()
    assert first.result_file.name == first_file
    assert first.result_file.storage.exists(first_file)
    with product.output_file.open("rb") as stored:
        assert stored.read() == before


@pytest.mark.django_db
def test_failed_slope_records_error_and_leaves_no_file(
    staff, operation, tmp_path, media_root
):
    source = _write(tmp_path / "nocrs.tif", np.ones((4, 4)), crs=None)
    product = Product.objects.create(
        operation=operation,
        name="nocrs",
        product_type=Product.Type.DSM,
        output_file=_upload(source.read_bytes(), "nocrs.tif"),
    )

    analysis = run_analysis(product, Analysis.Type.SLOPE, "Slope")

    assert analysis.status == Analysis.Status.FAILED
    assert "CRS" in analysis.error_message
    assert not analysis.result_file
    assert len(_stored_files(media_root)) == 1


# ---- Model constraints ----


def _violates(callable_):
    with pytest.raises(IntegrityError), transaction.atomic():
        callable_()


@pytest.mark.django_db
def test_asset_and_band_constraints(product, staff):
    asset = product.current_asset
    _violates(lambda: ProductAsset.objects.create(
        product=product, role=asset.role, variant="", version=1, file="x"
    ))
    ProductAsset.objects.create(
        product=product, role="clipped", version=2, file="x"
    )

    def band(**kwargs):
        values = {"asset": asset, "band_index": 1, "role": "nir",
                  "source": "operator", "declared_by": staff}
        return BandDeclaration.objects.create(**{**values, **kwargs})

    band()
    band(source="sensor_metadata", declared_by=None)
    _violates(band)
    _violates(lambda: band(band_index=0))
    _violates(lambda: band(band_index=2, declared_by=None))


@pytest.mark.django_db
def test_validation_and_processing_records(product, staff):
    run = ValidationRun.objects.create(
        product=product, asset=product.current_asset, validator_version="1"
    )
    CheckResult.objects.create(
        run=run, code="crs", severity="error", passed=False
    )
    request = ProcessingRequest.objects.create(
        product=product, requested_by=staff
    )
    RequestedProduct.objects.create(request=request, type="ndvi")

    assert run.results.get().passed is False
    assert request.items.get().status == "requested"
    _violates(lambda: RequestedProduct.objects.create(
        request=request, type="ndvi"
    ))


@pytest.mark.django_db
def test_qc_assignment_grant_is_idempotent_and_unique(staff, user):
    organization = Organization.objects.create(name="Org")
    values = {"stage": "qc1", "organization": organization}

    first = grant_assignment(granted_by=staff, user=staff, **values)
    again = grant_assignment(granted_by=staff, user=staff, **values)

    assert first.pk == again.pk
    _violates(lambda: QCAssignment.objects.create(
        user=staff, granted_by=staff, **values
    ))
    with pytest.raises(PermissionDenied):
        grant_assignment(granted_by=user, user=staff, **values)


@pytest.mark.django_db
def test_qc_review_related_manager_cannot_rewrite(product, staff):
    from apps.qc.models import AppendOnlyError

    review = QCReview.objects.create(
        product=product, asset=product.current_asset, sha256="0" * 64,
        stage="qc1", round=1, reviewer=staff, decision="approved",
        checklist_version="1",
    )

    with pytest.raises(AppendOnlyError):
        product.qc_reviews.update(notes="x")
    duplicate = QCReview(
        pk=review.pk, product=product, asset=product.current_asset,
        sha256="1" * 64, stage="qc1", round=1, reviewer=staff,
        decision="rejected", checklist_version="1",
    )
    _violates(duplicate.save)
    with pytest.raises(ProtectedError), transaction.atomic():
        product.delete()


@pytest.mark.django_db
def test_gis_settings_singleton_and_db_range(staff, user):
    record = get_gis_settings()
    assert record.clip_margin_value == Decimal("10")
    assert record.clip_margin_unit == "m"
    assert get_gis_settings().pk == record.pk

    _violates(GISSettings.objects.create)
    _violates(lambda: GISSettings.objects.update(clip_margin_value=101))
    _violates(lambda: GISSettings.objects.update(clip_margin_value=-1))
    update_gis_settings(
        staff, clip_margin_value=Decimal("328.08"), clip_margin_unit="ft"
    )
    with pytest.raises(PermissionDenied):
        update_gis_settings(
            user, clip_margin_value=Decimal("1"), clip_margin_unit="m"
        )
    with pytest.raises(ValidationError):
        update_gis_settings(
            staff, clip_margin_value=Decimal("1"), clip_margin_unit="km"
        )


# ---- Upgrading existing rows ----


@pytest.mark.django_db(transaction=True)
def test_existing_products_migrate_as_unpublished():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    old = [("products", "0003_productkind_alter_product_product_type_product_kind"),
           ("analysis", "0001_initial"), ("qc", None)]
    try:
        executor.migrate(old)
        apps = executor.loader.project_state(old[:2]).apps
        owner = apps.get_model("auth", "User").objects.create(username="o")
        farm = apps.get_model("farms", "Farm").objects.create(
            owner=owner, name="f"
        )
        survey = apps.get_model("operations", "Operation").objects.create(
            farm=farm, name="s"
        )
        row = apps.get_model("products", "Product").objects.create(
            operation=survey, name="legacy", output_file="a.tif"
        )
    finally:
        executor = MigrationExecutor(connection)
        executor.migrate(latest)

    product = Product.objects.get(pk=row.pk)
    assert product.review_status == Product.ReviewStatus.NOT_SUBMITTED
    assert product.processing_status == Product.ProcessingStatus.UPLOADED
    assert product.uploaded_by is None
    assert product.current_asset is None and product.approved_asset is None

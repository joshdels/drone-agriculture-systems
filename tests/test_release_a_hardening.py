"""Release A review fixes: integrity, hardening, withdrawal, tenancy."""
import os

import numpy as np
import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connection, transaction
from django.urls import reverse
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from apps.accounts.models import Membership, Organization
from apps.analysis.models import Analysis
from apps.analysis.services import run_analysis
from apps.products import services
from apps.products.models import Product, ProductAsset
from apps.products.services import (
    UploadError,
    find_orphaned_originals,
    ingest_upload,
    require_same_product,
    withdraw_product,
)
from apps.qc.models import AppendOnlyError, QCReview

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def staff(django_user_model):
    return django_user_model.objects.create_superuser(
        username="staff", password="pw12345!"
    )


def _tiff(crs="EPSG:32651"):
    with MemoryFile() as memory:
        with memory.open(
            driver="GTiff", width=4, height=4, count=1, dtype="float32",
            crs=crs, transform=from_origin(500000, 1600000, 1, 1),
        ) as dataset:
            dataset.write(np.ones((4, 4), dtype="float32"), 1)
        return memory.read()


def _upload(staff, operation, name="d.tif", **fields):
    fields.setdefault("name", "DSM")
    fields.setdefault("product_type", Product.Type.DSM)
    return ingest_upload(
        staff, operation, SimpleUploadedFile(name, _tiff()), **fields
    )


@pytest.fixture
def product(staff, operation):
    return _upload(staff, operation)


def _review(product, reviewer, **values):
    return QCReview(
        product=product, asset=product.current_asset, sha256="0" * 64,
        reviewer=reviewer, checklist_version="1",
        **{"stage": "qc1", "round": 1, "decision": "approved", **values},
    )


def _violates(callable_):
    with pytest.raises(IntegrityError), transaction.atomic():
        callable_()
        connection.check_constraints()


# ---- Integrity ----


def test_review_uniqueness_and_checks(product, staff, user):
    _review(product, staff).save()

    _violates(_review(product, user).save)  # same stage and round
    _violates(_review(product, staff, stage="qc2").save)  # same person
    _violates(_review(product, user, stage="qc2", round=0).save)
    _violates(_review(product, user, stage="qc3").save)
    _violates(_review(product, user, stage="qc2", decision="maybe").save)


def test_database_refuses_review_changes(product, staff):
    _review(product, staff).save()

    with pytest.raises(AppendOnlyError):
        QCReview.objects.bulk_create(
            [_review(product, staff)], update_conflicts=True,
            update_fields=["notes"], unique_fields=["id"],
        )
    for sql in ("UPDATE qc_qcreview SET notes = 'x'",
                "DELETE FROM qc_qcreview"):
        with pytest.raises(IntegrityError), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(sql)


def test_assets_cannot_cross_products(staff, operation, product):
    other = _upload(staff, operation, name="other.tif")

    with pytest.raises(ValidationError):
        require_same_product(product, other.current_asset)
    for field in ("current_asset", "approved_asset"):
        _violates(lambda: Product.objects.filter(pk=product.pk).update(
            **{field: other.current_asset}
        ))
    _violates(lambda: ProductAsset.objects.create(
        product=product, role="clipped", file="x",
        source_asset=other.current_asset,
    ))
    review = _review(product, staff)
    review.asset = other.current_asset
    _violates(review.save)


def test_derived_asset_needs_variant(product):
    _violates(lambda: ProductAsset.objects.create(
        product=product, role="derived", file="x"
    ))


def test_database_defaults_cover_omitted_columns(product):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = 'products_product' "
            "AND is_nullable = 'NO' AND column_default IS NOT NULL"
        )
        columns = {row[0] for row in cursor.fetchall()}

    assert {"processing_status", "review_status", "review_round",
            "withdrawal_reason"} <= columns


# ---- Upload hardening ----


def test_upload_without_crs_is_refused(staff, operation):
    with pytest.raises(UploadError, match="CRS"):
        ingest_upload(
            staff, operation,
            SimpleUploadedFile("a.tif", _tiff(crs=None)), name="a",
        )


def test_stored_extension_is_always_tif(staff, operation):
    product = _upload(staff, operation, name="evil.zip")

    assert product.output_file.name.endswith(".tif")


@pytest.mark.parametrize(
    "setting,value",
    [("MAX_RASTER_PIXELS", 15), ("MIN_FREE_DISK_MB", 10 ** 12)],
)
def test_upload_limits(staff, operation, settings, setting, value):
    setattr(settings, setting, value)

    with pytest.raises(UploadError):
        _upload(staff, operation)


def test_worker_abort_leaves_no_file(
    staff, operation, media_root, monkeypatch
):
    def abort(*args):
        raise SystemExit(1)

    monkeypatch.setattr(services, "_register_original", abort)

    with pytest.raises(SystemExit):
        _upload(staff, operation)

    assert not [p for p in media_root.rglob("*") if p.is_file()]


def test_oversized_body_is_refused_before_csrf(
    client, user, staff, operation, settings
):
    settings.MAX_ANONYMOUS_BODY_MB = 0
    url = reverse("products:upload", args=[operation.pk])

    assert client.post(url, {"name": "x"}).status_code == 413
    client.force_login(user)
    assert client.post(url, {"name": "x"}).status_code == 413
    client.force_login(staff)
    assert client.post(url, {"name": "x"}).status_code == 200


def test_sweep_lists_only_unreferenced_originals(product, media_root):
    stray = (media_root / product.output_file.name).with_name("stray.tif")
    stray.write_bytes(b"x")
    os.utime(stray, (0, 0))

    assert find_orphaned_originals() == [stray]
    call_command("sweep_orphaned_originals", delete=True)
    assert not stray.exists()
    assert product.output_file.storage.exists(product.output_file.name)


# ---- Provenance lock and tenancy ----


@pytest.mark.parametrize(
    "change", [{"product_type": "ndvi"}, {"kind": None}]
)
def test_type_and_kind_are_locked(client, staff, product, change):
    client.force_login(staff)

    response = client.patch(
        f"/api/products/{product.pk}/", change,
        content_type="application/json",
    )

    assert response.status_code == 400


def test_farm_and_organization_are_locked_with_products(
    client, staff, farm, operation, product
):
    first = Organization.objects.create(name="A")
    second = Organization.objects.create(name="B")
    other_farm = type(farm).objects.create(owner=staff, name="Other")
    client.force_login(staff)

    def patch(url, data):
        return client.patch(url, data, content_type="application/json")

    farm_url = f"/api/farms/{farm.pk}/"
    # A legacy farm may still be given its first organization.
    assert patch(farm_url, {"organization": str(first.pk)}).status_code == 200
    assert patch(farm_url, {"organization": str(second.pk)}).status_code == 400
    assert patch(farm_url, {"organization": None}).status_code == 400
    moved = patch(
        f"/api/surveys/{operation.pk}/", {"farm": str(other_farm.pk)}
    )
    assert moved.status_code == 400


# ---- Withdrawal and error disclosure ----


@pytest.fixture
def member(farm, django_user_model):
    farm.organization = Organization.objects.create(name="Client")
    farm.save(update_fields=["organization"])
    viewer = django_user_model.objects.create_user(username="viewer")
    Membership.objects.create(
        organization=farm.organization, user=viewer, role="viewer",
        status="active",
    )
    return viewer


def test_withdrawn_product_is_hidden_from_clients(
    client, staff, member, product
):
    analysis = run_analysis(product, Analysis.Type.ELEVATION, "Elevation")
    withdraw_product(staff, product, "Wrong farm")
    client.force_login(member)

    for url in (
        product.get_absolute_url(),
        reverse("products:download", args=[product.pk]),
        analysis.get_absolute_url(),
        f"/api/products/{product.pk}/",
    ):
        assert client.get(url).status_code == 404, url
    assert client.get("/api/products/").json() == []
    survey_page = client.get(product.operation.get_absolute_url())
    assert product.get_absolute_url().encode() not in survey_page.content

    client.force_login(staff)
    assert client.get(product.get_absolute_url()).status_code == 200


def test_failure_detail_is_staff_only(client, staff, member, product):
    analysis = Analysis.objects.create(
        product=product, name="x", analysis_type="slope",
        status="failed", error_message="/srv/secret/path",
    )

    client.force_login(member)
    assert b"/srv/secret" not in client.get(
        analysis.get_absolute_url()
    ).content
    client.force_login(staff)
    assert b"/srv/secret" in client.get(analysis.get_absolute_url()).content


# ---- Seed hardening ----


def test_seed_refuses_without_debug(settings):
    settings.DEBUG = False

    with pytest.raises(CommandError):
        call_command("seed_demo_data")


def test_seed_takes_passwords_from_env_once(
    settings, monkeypatch, django_user_model
):
    settings.DEBUG = True
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "from-env-123")
    monkeypatch.delenv("SEED_MANAGER_PASSWORD", raising=False)

    call_command("seed_demo_data")
    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "changed-456")
    call_command("seed_demo_data")

    users = django_user_model.objects
    assert users.get(username="demo_admin").check_password("from-env-123")
    assert not users.get(username="demo_manager").has_usable_password()
    assert not users.filter(username="admin").exists()

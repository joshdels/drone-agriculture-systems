"""Release A: withdrawal authorization, band limit, API body limit."""
import base64

import numpy as np
import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from apps.accounts.models import Membership, Organization
from apps.core.geospatial import raster
from apps.products.models import Product
from apps.products.services import (
    UploadError,
    ingest_upload,
    withdraw_product,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def staff(django_user_model):
    return django_user_model.objects.create_superuser(
        username="staff", password="pw12345!"
    )


def _file(bands=1):
    with MemoryFile() as memory:
        with memory.open(
            driver="GTiff", width=4, height=4, count=bands, dtype="uint8",
            crs="EPSG:32651", transform=from_origin(500000, 1600000, 1, 1),
        ) as dataset:
            dataset.write(np.ones((bands, 4, 4), dtype="uint8"))
        return SimpleUploadedFile("a.tif", memory.read())


@pytest.fixture
def product(staff, operation):
    return ingest_upload(staff, operation, _file(), name="Ortho")


@pytest.mark.parametrize("role", ["owner", "manager"])
def test_client_roles_cannot_withdraw(
    client, farm, product, django_user_model, role
):
    farm.organization = Organization.objects.create(name="Client")
    farm.save(update_fields=["organization"])
    member = django_user_model.objects.create_user(username=role)
    Membership.objects.create(
        organization=farm.organization, user=member, role=role,
        status="active",
    )
    client.force_login(member)
    url = reverse("products:withdraw", args=[product.pk])

    assert client.post(url, {"reason": "x"}).status_code == 403
    with pytest.raises(PermissionDenied):
        withdraw_product(member, product, "x")
    product.refresh_from_db()
    assert not product.is_withdrawn


def test_withdrawal_needs_reason_and_first_record_wins(staff, product):
    with pytest.raises(ValidationError):
        withdraw_product(staff, product, "   ")

    first = withdraw_product(staff, product, "Wrong farm")
    again = withdraw_product(staff, product, "Other reason")

    assert again.withdrawn_at == first.withdrawn_at
    assert again.withdrawal_reason == "Wrong farm"


def test_too_many_bands_is_refused(staff, operation):
    with pytest.raises(UploadError):
        ingest_upload(
            staff, operation, _file(raster.MAX_BANDS + 1), name="a"
        )
    assert not Product.objects.exists()


def test_api_body_limit_recognises_basic_auth_staff(
    client, staff, user, settings
):
    settings.MAX_ANONYMOUS_BODY_MB = 0

    def post(account):
        token = base64.b64encode(
            f"{account}:pw12345!".encode()
        ).decode()
        return client.post(
            "/api/products/", {"name": "x"},
            HTTP_AUTHORIZATION=f"Basic {token}",
        ).status_code

    assert post(user.username) == 413
    # Past the size limit; rejected only for the missing fields.
    assert post(staff.username) == 400

"""Locking tests: upload content validation, flight API tenancy, media access."""
import importlib
import io

import numpy as np
import pytest
import rasterio
from django.conf.urls.static import static
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import clear_url_caches, reverse
from PIL import Image
from rasterio.transform import from_origin

import config.urls
from apps.accounts.models import Membership, Organization
from apps.analysis.models import Analysis
from apps.farms.models import Farm
from apps.flights.models import Flight, FlightImage
from apps.flights.services import (
    ImageValidationError,
    add_images,
    validate_image,
)
from apps.operations.models import Operation
from apps.products.models import Product


pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    root = tmp_path / "media"
    root.mkdir()
    settings.MEDIA_ROOT = root
    return root


@pytest.fixture
def staff(django_user_model):
    return django_user_model.objects.create_user(
        username="staff", password="pw12345!", is_staff=True
    )


def _stored_files(root):
    return [path for path in root.rglob("*") if path.is_file()]


def _image_bytes(fmt):
    buffer = io.BytesIO()
    Image.new("RGB", (4, 4), (30, 120, 40)).save(buffer, format=fmt)
    return buffer.getvalue()


def _tiff_without_crs():
    with rasterio.MemoryFile() as memory:
        with memory.open(
            driver="GTiff",
            width=4,
            height=4,
            count=1,
            dtype="uint8",
            transform=from_origin(0, 4, 1, 1),
        ) as dataset:
            dataset.write(np.ones((4, 4), dtype="uint8"), 1)
        return memory.read()


def _georeferenced_tiff():
    with rasterio.MemoryFile() as memory:
        with memory.open(
            driver="GTiff",
            width=4,
            height=4,
            count=1,
            dtype="uint8",
            crs="EPSG:32651",
            transform=from_origin(500000, 1600000, 1, 1),
        ) as dataset:
            dataset.write(np.ones((4, 4), dtype="uint8"), 1)
        return memory.read()


VRT_STUB = (
    b'<VRTDataset rasterXSize="1" rasterYSize="1">'
    b'<VRTRasterBand dataType="Byte" band="1"><SimpleSource>'
    b"<SourceFilename>/etc/hostname</SourceFilename>"
    b"</SimpleSource></VRTRasterBand></VRTDataset>"
)

BAD_UPLOADS = [
    pytest.param("notes.jpg", lambda: b"just some text", id="text-as-jpg"),
    pytest.param("stub.tif", lambda: VRT_STUB, id="vrt-as-tif"),
    pytest.param("empty.png", lambda: b"", id="empty-png"),
    pytest.param("photo.png", lambda: _image_bytes("JPEG"), id="jpeg-as-png"),
    pytest.param(
        "magic.jpg", lambda: b"\xff\xd8\xff garbage", id="jpeg-magic-only"
    ),
    pytest.param(
        "magic.png", lambda: b"\x89PNG\r\n\x1a\n garbage", id="png-magic-only"
    ),
    pytest.param(
        "magic.tif", lambda: b"II*\0 garbage", id="tiff-magic-only"
    ),
]

GOOD_UPLOADS = [
    pytest.param("photo.jpg", lambda: _image_bytes("JPEG"), id="jpeg"),
    pytest.param("photo.png", lambda: _image_bytes("PNG"), id="png"),
    pytest.param("plain.tif", _tiff_without_crs, id="tiff-no-crs"),
]


# ---- Upload validation ----


@pytest.mark.parametrize("name,content", BAD_UPLOADS)
def test_invalid_image_content_is_rejected(
    flight, media_root, name, content
):
    data = content()

    with pytest.raises(ImageValidationError):
        validate_image(SimpleUploadedFile(name, data))
    created, errors = add_images(flight, [SimpleUploadedFile(name, data)])

    assert created == []
    assert len(errors) == 1
    assert name in errors[0]
    assert not FlightImage.objects.exists()
    assert _stored_files(media_root) == []


@pytest.mark.parametrize("name,content", GOOD_UPLOADS)
def test_valid_images_are_stored_byte_for_byte(flight, name, content):
    data = content()
    validate_image(SimpleUploadedFile(name, data))

    created, errors = add_images(flight, [SimpleUploadedFile(name, data)])

    assert errors == []
    assert len(created) == 1
    image = FlightImage.objects.get()
    assert image.file_size == len(data)
    with image.image.open("rb") as stored:
        assert stored.read() == data


def test_mixed_batch_keeps_only_valid_files(flight, media_root):
    good = _image_bytes("PNG")

    created, errors = add_images(flight, [
        SimpleUploadedFile("bad.jpg", b"text"),
        SimpleUploadedFile("good.png", good),
    ])

    assert [image.original_filename for image in created] == ["good.png"]
    assert len(errors) == 1
    assert [path.read_bytes() for path in _stored_files(media_root)] == [good]


@pytest.mark.parametrize(
    "name,content,accepted",
    [
        ("plain.tif", _tiff_without_crs, True),
        ("magic.tif", lambda: b"II*\0 garbage", False),
        ("stub.tif", lambda: VRT_STUB, False),
    ],
)
def test_disk_spooled_tiff_upload_is_validated(
    client, staff, flight, media_root, settings, name, content, accepted
):
    """Covers the temporary_file_path branch used for large uploads."""
    settings.FILE_UPLOAD_MAX_MEMORY_SIZE = 0
    data = content()
    client.force_login(staff)

    response = client.post(
        reverse("flights:upload", args=[flight.pk]),
        {"images": SimpleUploadedFile(name, data)},
    )

    assert response.status_code == 302
    assert FlightImage.objects.count() == int(accepted)
    assert [path.read_bytes() for path in _stored_files(media_root)] == (
        [data] if accepted else []
    )


def test_non_staff_cannot_upload_flight_images(
    client, user, flight, media_root
):
    client.force_login(user)

    response = client.post(
        reverse("flights:upload", args=[flight.pk]),
        {"images": SimpleUploadedFile("photo.png", _image_bytes("PNG"))},
    )

    assert response.status_code == 403
    assert not FlightImage.objects.exists()
    assert _stored_files(media_root) == []


# ---- Flight API tenancy ----


def _organization_farm(name, member):
    """An organization farm that ``member`` can reach only via membership."""
    owner, _ = get_user_model().objects.get_or_create(username="landholder")
    organization = Organization.objects.create(name=name)
    Membership.objects.create(
        organization=organization,
        user=member,
        role=Membership.Role.VIEWER,
        status=Membership.Status.ACTIVE,
    )
    return Farm.objects.create(
        organization=organization, owner=owner, name=f"{name} Farm"
    )


@pytest.fixture
def shared_flight(user, other_user, staff):
    farm_a = _organization_farm("Org A", user)
    farm_b = _organization_farm("Org B", other_user)
    flight = Flight.objects.create(owner=other_user, name="Shared")
    flight.farms.add(farm_a, farm_b)
    return flight, farm_a, farm_b


@pytest.mark.parametrize("detail", [False, True], ids=["list", "detail"])
def test_flight_api_hides_other_organization_farms_and_owner(
    client, user, shared_flight, detail
):
    flight, farm_a, farm_b = shared_flight
    client.force_login(user)
    url = f"/api/flights/{flight.pk}/" if detail else "/api/flights/"

    response = client.get(url)

    assert response.status_code == 200
    item = response.json() if detail else response.json()[0]
    assert item["id"] == str(flight.pk)
    assert item["farms"] == [str(farm_a.pk)]
    assert "owner" not in item
    assert str(farm_b.pk) not in response.content.decode()


@pytest.mark.parametrize("detail", [False, True], ids=["list", "detail"])
def test_flight_api_shows_staff_all_farms(
    client, staff, shared_flight, detail
):
    flight, farm_a, farm_b = shared_flight
    client.force_login(staff)
    url = f"/api/flights/{flight.pk}/" if detail else "/api/flights/"

    response = client.get(url)

    assert response.status_code == 200
    item = response.json() if detail else response.json()[0]
    assert sorted(item["farms"]) == sorted([str(farm_a.pk), str(farm_b.pk)])


def test_flight_api_non_staff_cannot_patch_shared_flight(
    client, user, shared_flight
):
    flight, farm_a, farm_b = shared_flight
    client.force_login(user)

    response = client.patch(
        f"/api/flights/{flight.pk}/",
        {"farms": [str(farm_a.pk)]},
        content_type="application/json",
    )

    assert response.status_code == 403
    assert set(flight.farms.all()) == {farm_a, farm_b}


def test_flight_api_staff_post_and_patch_persist_farms_and_owner(
    client, staff, user, other_user, shared_flight
):
    _, farm_a, farm_b = shared_flight
    client.force_login(staff)

    created = client.post(
        "/api/flights/",
        {
            "name": "API flight",
            "owner": user.pk,
            "farms": [str(farm_a.pk), str(farm_b.pk)],
        },
        content_type="application/json",
    )

    assert created.status_code == 201, created.content
    flight = Flight.objects.get(pk=created.json()["id"])
    assert flight.owner == user
    assert set(flight.farms.all()) == {farm_a, farm_b}

    patched = client.patch(
        f"/api/flights/{flight.pk}/",
        {"farms": [str(farm_b.pk)], "owner": other_user.pk},
        content_type="application/json",
    )

    assert patched.status_code == 200, patched.content
    assert patched.json()["farms"] == [str(farm_b.pk)]
    flight.refresh_from_db()
    assert flight.owner == other_user
    assert list(flight.farms.all()) == [farm_b]


# ---- Media and product delivery ----


@pytest.fixture
def debug_urlconf(settings):
    """Rebuild the URLconf as it would be built with DEBUG=True."""
    original = settings.DEBUG

    def rebuild():
        clear_url_caches()
        importlib.reload(config.urls)
        clear_url_caches()

    settings.DEBUG = True
    rebuild()
    try:
        yield
    finally:
        settings.DEBUG = original
        rebuild()


def test_media_is_not_routed_even_in_debug(
    client, staff, media_root, debug_urlconf, settings
):
    (media_root / "secret.txt").write_text("secret")
    # Guard against a false pass: the DEBUG override really is in effect.
    assert static(settings.MEDIA_URL, document_root=media_root)
    client.force_login(staff)

    response = client.get("/media/secret.txt")

    assert response.status_code == 404


@pytest.fixture
def assets(operation):
    """A product with preview and an analysis result on the ``user`` farm."""
    preview = _image_bytes("PNG")
    product = Product.objects.create(
        operation=operation,
        name="Ortho",
        output_file=ContentFile(_tiff_without_crs(), name="ortho.tif"),
        preview_file=ContentFile(preview, name="preview.png"),
    )
    analysis = Analysis.objects.create(
        product=product,
        name="Stats",
        analysis_type=Analysis.Type.OTHER,
        result_file=ContentFile(b'{"ok": true}', name="result.json"),
    )
    return product, analysis


@pytest.fixture
def org_b_member(other_user):
    _organization_farm("Org B", other_user)
    return other_user


def _assert_no_media_urls(payload):
    assert "output_file" not in payload
    assert "preview_file" not in payload
    assert not any("/media/" in str(value) for value in payload.values())


@pytest.mark.parametrize("detail", [False, True], ids=["list", "detail"])
def test_product_api_emits_download_url_and_no_media_urls(
    client, user, assets, detail
):
    product, _ = assets
    client.force_login(user)
    url = f"/api/products/{product.pk}/" if detail else "/api/products/"

    response = client.get(url)

    assert response.status_code == 200
    item = response.json() if detail else response.json()[0]
    assert item["download_url"] == (
        f"http://testserver/products/{product.pk}/download/"
    )
    _assert_no_media_urls(item)
    assert b"/media/" not in response.content


def test_staff_can_still_upload_products_through_api(
    client, staff, operation
):
    data = _georeferenced_tiff()
    preview = _image_bytes("PNG")
    client.force_login(staff)

    response = client.post("/api/products/", {
        "operation": str(operation.pk),
        "name": "Uploaded",
        "product_type": Product.Type.ORTHOMOSAIC,
        "output_file": SimpleUploadedFile("ortho.tif", data),
        "preview_file": SimpleUploadedFile("preview.png", preview),
    })

    assert response.status_code == 201, response.content
    _assert_no_media_urls(response.json())
    assert "download_url" in response.json()
    product = Product.objects.get(pk=response.json()["id"])
    with product.output_file.open("rb") as stored:
        assert stored.read() == data
    # Previews are server-generated; a client-supplied one is ignored.
    assert not product.preview_file


ROUTES = ["products:preview", "analysis:download"]


def _route_target(route, assets):
    """Return (url, FieldFile) for one protected file route."""
    product, analysis = assets
    if route == "products:preview":
        return reverse(route, args=[product.pk]), product.preview_file
    return reverse(route, args=[analysis.pk]), analysis.result_file


@pytest.mark.parametrize("route", ROUTES)
def test_file_route_requires_login(client, assets, route):
    url, _ = _route_target(route, assets)

    response = client.get(url)

    assert response.status_code == 302
    assert response.url.startswith(reverse("accounts:login"))


@pytest.mark.parametrize("route", ROUTES)
def test_file_route_is_hidden_from_other_organization(
    client, org_b_member, assets, route
):
    url, _ = _route_target(route, assets)
    client.force_login(org_b_member)

    assert client.get(url).status_code == 404


@pytest.mark.parametrize("route", ROUTES)
def test_file_route_serves_authorized_organization_member(
    client, django_user_model, farm, assets, route
):
    member = django_user_model.objects.create_user(
        username="org-a-viewer", password="pw12345!"
    )
    farm.organization = Organization.objects.create(name="Org A")
    farm.save(update_fields=["organization"])
    Membership.objects.create(
        organization=farm.organization,
        user=member,
        role=Membership.Role.VIEWER,
        status=Membership.Status.ACTIVE,
    )
    url, field = _route_target(route, assets)
    with field.open("rb") as stored:
        expected = stored.read()
    client.force_login(member)

    response = client.get(url)

    assert response.status_code == 200
    assert b"".join(response.streaming_content) == expected
    if route == "analysis:download":
        assert response["Content-Disposition"].startswith("attachment")
        assert "stats.json" in response["Content-Disposition"]
    else:
        assert response["Content-Type"] == "image/png"
        assert response["Cache-Control"] == "private, max-age=300"
        assert "Cookie" in response["Vary"]


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("missing", ["on-disk", "field"])
def test_file_route_returns_404_for_missing_file(
    client, user, assets, route, missing
):
    url, field = _route_target(route, assets)
    if missing == "on-disk":
        field.storage.delete(field.name)
    else:
        type(field.instance).objects.filter(pk=field.instance.pk).update(
            **{field.field.name: ""}
        )
    client.force_login(user)

    assert client.get(url).status_code == 404


@pytest.mark.parametrize("name", ["page.html", "vector.svg", "blob"])
def test_preview_refuses_non_image_files(client, user, assets, name):
    product, _ = assets
    product.preview_file.save(
        name, ContentFile(b"<svg onload=alert(1)></svg>")
    )
    client.force_login(user)

    response = client.get(reverse("products:preview", args=[product.pk]))

    assert response.status_code == 404


def test_detail_pages_link_protected_routes(client, user, assets):
    product, analysis = assets
    client.force_login(user)

    product_page = client.get(product.get_absolute_url())
    analysis_page = client.get(analysis.get_absolute_url())

    assert product_page.status_code == 200
    assert analysis_page.status_code == 200
    preview_url = reverse("products:preview", args=[product.pk])
    download_url = reverse("analysis:download", args=[analysis.pk])
    assert preview_url.encode() in product_page.content
    assert download_url.encode() in analysis_page.content
    assert b"/media/" not in product_page.content
    assert b"/media/" not in analysis_page.content

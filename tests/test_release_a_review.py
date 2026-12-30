"""Release A review fixes: constraints, upload checks, visibility."""
import numpy as np
import pytest
from affine import Affine
from django.contrib.gis.geos import Point
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.urls import reverse
from rasterio.enums import ColorInterp
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from apps.accounts.management.commands.seed_demo_data import (
    Command as SeedCommand,
)
from apps.accounts.models import Membership, Organization
from apps.analysis.models import Analysis
from apps.analysis.services import run_analysis
from apps.core.access import visible_tree_revisions, visible_trees
from apps.farms.models import Farm
from apps.farms.services import (
    farm_tree_vector_tile,
    portfolio_dashboard_data,
)
from apps.operations.models import Operation
from apps.products.models import (
    BandDeclaration,
    CheckResult,
    ProcessingRequest,
    Product,
    ProductAsset,
    ProductKind,
    RequestedProduct,
    ValidationRun,
)
from apps.products.services import (
    UploadError,
    ingest_upload,
    validate_upload,
    withdraw_product,
)
from apps.qc.models import QCAssignment, QCReview
from apps.trees.models import TreeRevision
from apps.trees.services import create_tree

pytestmark = pytest.mark.django_db

UTM = from_origin(500000, 1600000, 1, 1)


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    return settings.MEDIA_ROOT


@pytest.fixture
def staff(django_user_model):
    return django_user_model.objects.create_superuser(
        username="staff", password="pw12345!"
    )


def _tiff(
    bands=1, size=4, crs="EPSG:32651", transform=UTM, colorinterp=None,
    **profile,
):
    with MemoryFile() as memory:
        with memory.open(
            driver="GTiff", width=size, height=size, count=bands,
            dtype="uint8", crs=crs, transform=transform, **profile,
        ) as dataset:
            dataset.write(np.ones((bands, size, size), dtype="uint8"))
            if colorinterp:
                dataset.colorinterp = colorinterp
        return memory.read()


def _file(content=None):
    return SimpleUploadedFile("a.tif", content or _tiff())


def _upload(staff, operation, **fields):
    fields.setdefault("name", "Ortho")
    fields.setdefault("product_type", Product.Type.ORTHOMOSAIC)
    return ingest_upload(staff, operation, _file(), **fields)


@pytest.fixture
def product(staff, operation):
    return _upload(staff, operation)


def _stored_files(root):
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


# ---- Database constraints ----


def _violates(constraint, callable_):
    with pytest.raises(IntegrityError, match=constraint):
        with transaction.atomic():
            callable_()


@pytest.mark.parametrize("field,constraint", [
    ("processing_status", "product_processing_status_valid"),
    ("review_status", "product_review_status_valid"),
])
def test_product_status_must_be_a_choice(product, field, constraint):
    rows = Product.objects.filter(pk=product.pk)

    _violates(constraint, lambda: rows.update(**{field: "bogus"}))


def test_approved_product_needs_an_approved_asset(product):
    rows = Product.objects.filter(pk=product.pk)

    _violates(
        "product_approved_has_asset",
        lambda: rows.update(review_status="approved"),
    )
    rows.update(review_status="approved", approved_asset=product.current_asset)


def test_product_has_only_one_original(product):
    # Version 2 does not collide with the per-version uniqueness.
    _violates("one_original_per_product", lambda: ProductAsset.objects.create(
        product=product, role="original", version=2, file="x", sha256="a" * 64
    ))


def test_original_needs_a_checksum_but_others_do_not(operation):
    bare = Product.objects.create(operation=operation, name="bare")

    _violates(
        "original_asset_has_checksum",
        lambda: ProductAsset.objects.create(
            product=bare, role="original", file="x", sha256=""
        ),
    )
    ProductAsset.objects.create(product=bare, role="clipped", file="x")


def test_child_record_choices_are_enforced(product, staff):
    asset = product.current_asset
    run = ValidationRun.objects.create(
        product=product, asset=asset, validator_version="1"
    )
    request = ProcessingRequest.objects.create(
        product=product, requested_by=staff
    )

    _violates("asset_role_valid", lambda: ProductAsset.objects.create(
        product=product, role="bogus", file="x"
    ))
    _violates("band_role_valid", lambda: BandDeclaration.objects.create(
        asset=asset, band_index=1, role="bogus", source="operator",
        declared_by=staff,
    ))
    _violates("check_result_severity_valid", lambda: CheckResult.objects.create(
        run=run, code="crs", severity="bogus", passed=False
    ))
    _violates(
        "requested_product_status_valid",
        lambda: RequestedProduct.objects.create(
            request=request, type="slope", status="bogus"
        ),
    )
    _violates("validation_run_status_valid", lambda: (
        ValidationRun.objects.filter(pk=run.pk).update(status="bogus")
    ))


def test_assignment_revocation_is_recorded_both_ways(staff):
    organization = Organization.objects.create(name="Org")
    assignment = QCAssignment.objects.create(
        user=staff, stage="qc1", organization=organization, granted_by=staff
    )
    rows = QCAssignment.objects.filter(pk=assignment.pk)
    now = assignment.created_at

    for bad in (
        {"is_active": False},
        {"is_active": False, "revoked_at": now},
        {"is_active": False, "revoked_by": staff},
        {"revoked_at": now},
        {"revoked_by": staff},
    ):
        _violates(
            "qc_assignment_revocation_audited", lambda: rows.update(**bad)
        )
    rows.update(is_active=False, revoked_by=staff, revoked_at=now)


# ---- Upload validation ----


def _refused(staff, operation, content, match, **fields):
    fields.setdefault("name", "a")
    with pytest.raises(UploadError, match=match):
        ingest_upload(staff, operation, _file(content), **fields)
    assert not Product.objects.exists()


def test_ndvi_type_and_kind_are_refused(staff, operation):
    _refused(staff, operation, _tiff(), "NDVI", product_type="ndvi")
    kind, _ = ProductKind.objects.get_or_create(
        code="ndvi", defaults={"name": "NDVI", "data_type": "raster"}
    )
    _refused(staff, operation, _tiff(), "NDVI", kind=kind)


def test_api_refuses_ndvi_upload(client, staff, operation):
    client.force_login(staff)

    response = client.post("/api/products/", {
        "operation": str(operation.pk), "name": "n",
        "product_type": "ndvi", "output_file": _file(),
    })

    assert response.status_code == 400
    assert not Product.objects.exists()


@pytest.mark.parametrize("product_type", ["dsm", "dtm"])
def test_elevation_needs_exactly_one_data_band(
    staff, operation, product_type
):
    _refused(
        staff, operation, _tiff(bands=2), "exactly one data band",
        product_type=product_type,
    )


def test_elevation_may_carry_an_alpha_band(staff, operation):
    content = _tiff(
        bands=2, colorinterp=[ColorInterp.gray, ColorInterp.alpha],
        alpha="yes",
    )

    product = ingest_upload(
        staff, operation, _file(content), name="a", product_type="dsm"
    )

    assert product.spatial_metadata["data_band_count"] == 1


@pytest.mark.parametrize("crs,transform,match", [
    ("EPSG:32651", Affine.identity(), "georeferencing"),
    ("EPSG:32651", Affine(1, 1, 500000, 1, 1, 1600000), "georeferencing"),
    # Metre coordinates labelled as degrees.
    ("EPSG:4326", UTM, "Earth"),
])
@pytest.mark.filterwarnings("ignore::rasterio.errors.NotGeoreferencedWarning")
def test_unusable_transform_is_refused(
    staff, operation, crs, transform, match
):
    _refused(
        staff, operation, _tiff(crs=crs, transform=transform), match
    )


def test_truncated_file_is_refused_and_leaves_nothing(
    staff, operation, media_root
):
    whole = _tiff(size=256)
    truncated = whole[:len(whole) // 2]

    # The header alone looks fine; only the pixel read can tell.
    validate_upload(_file(truncated), read_pixels=False)
    _refused(staff, operation, truncated, "could not be read")
    assert not _stored_files(media_root)


def test_upload_view_reports_truncated_file(client, staff, operation):
    whole = _tiff(size=256)
    client.force_login(staff)

    response = client.post(
        reverse("products:upload", args=[operation.pk]),
        {
            "name": "a", "product_type": "orthomosaic",
            "file": _file(whole[:len(whole) // 2]),
        },
    )

    assert response.status_code == 200
    assert b"could not be read" in response.content
    assert not Product.objects.exists()


def test_upload_populates_footprint_in_wgs84(product):
    product.refresh_from_db()

    assert product.footprint.geom_type == "MultiPolygon"
    assert product.footprint.srid == 4326
    west, south, east, north = product.footprint.extent
    # Easting 500000 is the central meridian of UTM zone 51N.
    assert west == pytest.approx(123.0, abs=1e-4)
    assert 14 < south < north < 15
    assert east - west == pytest.approx(4 / 107_500, rel=0.05)


# ---- Visibility and tenancy ----


def _member(django_user_model, farm, name):
    organization = Organization.objects.create(name=name)
    if farm is not None:
        farm.organization = organization
        farm.save(update_fields=["organization"])
    account = django_user_model.objects.create_user(username=name)
    Membership.objects.create(
        organization=organization, user=account, role="owner",
        status="active",
    )
    return account


@pytest.fixture
def member(django_user_model, farm):
    return _member(django_user_model, farm, "org-a")


@pytest.fixture
def outsider(django_user_model, staff):
    """An owner of another organization, with a farm of their own."""
    other = Farm.objects.create(owner=staff, name="Other farm")
    Operation.objects.create(farm=other, name="Other survey")
    return _member(django_user_model, other, "org-b")


def _product_urls(product, analysis):
    return [
        product.get_absolute_url(),
        reverse("products:download", args=[product.pk]),
        reverse("products:preview", args=[product.pk]),
        analysis.get_absolute_url(),
        f"/api/products/{product.pk}/",
    ]


def test_other_organization_cannot_reach_products(
    client, member, outsider, product
):
    analysis = run_analysis(product, Analysis.Type.ELEVATION, "Elevation")
    product.preview_file.save("p.png", SimpleUploadedFile("p.png", b"png"))
    client.force_login(member)
    for url in _product_urls(product, analysis):
        response = client.get(url)
        assert response.status_code == 200, url
        if response.streaming:
            b"".join(response.streaming_content)

    client.force_login(outsider)

    for url in _product_urls(product, analysis):
        assert client.get(url).status_code == 404, url
    assert client.get("/api/products/").json() == []


@pytest.mark.parametrize("state", ["failed", "quarantined"])
def test_unusable_products_are_staff_only(
    client, staff, member, product, state
):
    analysis = run_analysis(product, Analysis.Type.ELEVATION, "Elevation")
    Product.objects.filter(pk=product.pk).update(processing_status=state)
    client.force_login(member)

    for url in _product_urls(product, analysis):
        assert client.get(url).status_code == 404, url
    assert client.get("/api/products/").json() == []
    survey_page = client.get(product.operation.get_absolute_url())
    assert product.get_absolute_url().encode() not in survey_page.content

    client.force_login(staff)
    assert client.get(product.get_absolute_url()).status_code == 200
    assert len(client.get("/api/products/").json()) == 1


@pytest.fixture
def trees(staff, farm, product):
    """One tree from a product and one with no source."""
    sourced = create_tree(
        farm=farm, location=Point(123.0, 14.47, srid=4326),
        edited_by=staff, source_product=product,
    )
    manual = create_tree(
        farm=farm, location=Point(123.001, 14.471, srid=4326),
        edited_by=staff,
    )
    return sourced, manual


def _seen_by(client, account, farm):
    client.force_login(account)
    listed = client.get("/api/trees/").json()
    counts = client.get(f"/api/farms/{farm.pk}/").json()["tree_counts"]
    return (
        {row["id"] for row in listed},
        {str(row.tree_id) for row in visible_tree_revisions(account)},
        counts["total"],
    )


def test_trees_of_withdrawn_product_are_staff_only(
    client, staff, member, farm, product, trees
):
    sourced, manual = (str(tree.pk) for tree in trees)
    both = {sourced, manual}
    assert _seen_by(client, member, farm) == (both, both, 2)

    withdraw_product(staff, product, "Wrong farm")

    assert _seen_by(client, member, farm) == ({manual}, {manual}, 1)
    assert client.get(f"/api/trees/{sourced}/").status_code == 404
    data = portfolio_dashboard_data(member, Farm.objects.filter(pk=farm.pk))
    assert data["farms"][0]["trees"] == 1
    assert data["farms"][0]["activeTrees"] == 1
    assert list(visible_trees(member)) == [trees[1]]

    assert _seen_by(client, staff, farm) == (both, both, 2)


def test_tree_tile_omits_withdrawn_trees(
    client, staff, member, farm, product, trees
):
    sourced, manual = (str(tree.pk).encode() for tree in trees)
    url = reverse("farms:tree-tile", args=[0, 0, 0])
    withdraw_product(staff, product, "Wrong farm")

    client.force_login(member)
    tile = client.get(url).content
    assert manual in tile and sourced not in tile

    client.force_login(staff)
    assert sourced in client.get(url).content
    assert sourced not in farm_tree_vector_tile([farm.pk], 0, 0, 0)


def test_other_organization_sees_no_trees(client, outsider, farm, trees):
    client.force_login(outsider)

    assert client.get("/api/trees/").json() == []
    assert client.get("/api/tree-revisions/").json() == []
    assert client.get(f"/api/trees/{trees[0].pk}/").status_code == 404


def test_tree_revision_api_lists_revisions(client, staff, trees):
    client.force_login(staff)

    response = client.get("/api/tree-revisions/")

    assert len(response.json()) == 2


def _listed_revisions(client):
    response = client.get("/api/tree-revisions/")
    assert response.status_code == 200
    return sorted((row["tree"], row["version"]) for row in response.json())


@pytest.mark.parametrize("state", ["failed", "quarantined"])
def test_trees_of_unusable_product_are_staff_only(
    client, staff, member, farm, product, trees, state
):
    sourced, manual = (str(tree.pk) for tree in trees)
    both = {sourced, manual}
    assert _seen_by(client, member, farm) == (both, both, 2)

    Product.objects.filter(pk=product.pk).update(processing_status=state)

    assert _seen_by(client, member, farm) == ({manual}, {manual}, 1)
    assert client.get(f"/api/trees/{sourced}/").status_code == 404
    assert _listed_revisions(client) == [(manual, 1)]
    farms = Farm.objects.filter(pk=farm.pk)
    row = portfolio_dashboard_data(member, farms)["farms"][0]
    assert (row["trees"], row["activeTrees"], row["inactiveTrees"]) == (
        1, 1, 0
    )
    tile = client.get(reverse("farms:tree-tile", args=[0, 0, 0])).content
    assert manual.encode() in tile and sourced.encode() not in tile

    assert _seen_by(client, staff, farm) == (both, both, 2)
    assert client.get(f"/api/trees/{sourced}/").status_code == 200
    row = portfolio_dashboard_data(staff, farms)["farms"][0]
    assert (row["trees"], row["activeTrees"]) == (2, 2)
    tile = client.get(reverse("farms:tree-tile", args=[0, 0, 0])).content
    assert manual.encode() in tile and sourced.encode() in tile


@pytest.mark.parametrize("revision_source", ["none", "visible"])
def test_revision_of_hidden_tree_is_hidden(
    client, staff, member, operation, product, trees, revision_source
):
    sourced, manual = trees
    source = None
    if revision_source == "visible":
        source = _upload(staff, operation, name="Good")
    TreeRevision.objects.create(
        tree=sourced, version=2, location=sourced.location,
        status=sourced.status, edited_by=staff, source_product=source,
    )
    client.force_login(member)
    assert (str(sourced.pk), 2) in _listed_revisions(client)

    withdraw_product(staff, product, "Wrong farm")

    assert _listed_revisions(client) == [(str(manual.pk), 1)]
    assert [r.tree_id for r in visible_tree_revisions(member)] == [manual.pk]
    client.force_login(staff)
    assert len(_listed_revisions(client)) == 3


def test_member_tree_revision_api_lists_only_authorized_rows(
    client, staff, member, trees
):
    other = Farm.objects.create(owner=staff, name="Unrelated farm")
    create_tree(
        farm=other, location=Point(121.0, 14.0, srid=4326), edited_by=staff
    )
    client.force_login(member)

    assert _listed_revisions(client) == sorted(
        (str(tree.pk), 1) for tree in trees
    )


# ---- Demo seed cleanup ----


def test_discard_removes_an_approved_seeded_product(product):
    Product.objects.filter(pk=product.pk).update(
        review_status="approved", approved_asset=product.current_asset
    )
    product.refresh_from_db()

    assert SeedCommand()._discard(product) is True

    assert not Product.objects.filter(pk=product.pk).exists()
    assert not ProductAsset.objects.filter(product_id=product.pk).exists()


# ---- Constraint literals match the field choices ----


def _in_list(condition, lookup):
    for child in condition.children:
        if isinstance(child, Q):
            found = _in_list(child, lookup)
            if found is not None:
                return found
        elif child[0] == lookup:
            return list(child[1])
    return None


@pytest.mark.parametrize("model,field,constraint", [
    (Product, "processing_status", "product_processing_status_valid"),
    (Product, "review_status", "product_review_status_valid"),
    (ProductAsset, "role", "asset_role_valid"),
    (ValidationRun, "status", "validation_run_status_valid"),
    (CheckResult, "severity", "check_result_severity_valid"),
    (BandDeclaration, "role", "band_role_valid"),
    (BandDeclaration, "source", "band_source_valid"),
    (RequestedProduct, "status", "requested_product_status_valid"),
    (QCAssignment, "stage", "qc_assignment_stage_valid"),
    (QCReview, "stage", "qc_review_stage_valid"),
    (QCReview, "decision", "qc_review_decision_valid"),
])
def test_constraint_list_matches_field_choices(model, field, constraint):
    (check,) = [c for c in model._meta.constraints if c.name == constraint]
    allowed = _in_list(check.condition, f"{field}__in")
    choices = [value for value, _ in model._meta.get_field(field).choices]

    assert sorted(allowed) == sorted(choices)


# ---- Backfill ----


def test_backfill_only_touches_products_without_an_original(
    staff, operation, product
):
    before = list(ProductAsset.objects.values_list("pk", "method"))
    legacy = Product.objects.create(
        operation=operation, name="legacy", output_file=_file()
    )
    # Some other asset must not count as an original.
    ProductAsset.objects.create(
        product=legacy, role="preview", file=legacy.output_file.name
    )

    call_command("backfill_assets")

    original = legacy.assets.get(role=ProductAsset.Role.ORIGINAL)
    assert original.method == "backfill"
    assert len(original.sha256) == 64
    legacy.refresh_from_db()
    assert legacy.current_asset == original
    assert list(
        product.assets.values_list("pk", "method")
    ) == before
    assert product.current_asset.method == ""

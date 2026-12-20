import pytest
from django.contrib.gis.geos import Point
from django.utils import timezone

from apps.accounts.models import Membership, Organization
from apps.core.access import visible_farms
from apps.farms.models import Farm, FarmAssignment
from apps.flights.models import Flight
from apps.operations.models import Operation
from apps.products.models import Product, ProductKind
from apps.trees.models import Tree
from apps.trees.services import create_tree, revise_tree, tree_counts


pytestmark = pytest.mark.django_db


def test_active_company_manager_sees_all_company_farms(user, other_user):
    organization = Organization.objects.create(name="Grower Corp")
    Membership.objects.create(
        organization=organization,
        user=user,
        role=Membership.Role.MANAGER,
        status=Membership.Status.ACTIVE,
        joined_at=timezone.now(),
    )
    visible = Farm.objects.create(
        organization=organization, owner=other_user, name="Company Farm"
    )
    hidden = Farm.objects.create(owner=other_user, name="Other Farm")

    assert list(visible_farms(user)) == [visible]
    assert hidden not in visible_farms(user)


@pytest.mark.parametrize(
    "role",
    [
        Membership.Role.ANALYST,
        Membership.Role.FIELD_STAFF,
        Membership.Role.VIEWER,
    ],
)
def test_active_company_read_roles_see_company_farms(
    user, other_user, role
):
    organization = Organization.objects.create(name="Client Company")
    Membership.objects.create(
        organization=organization,
        user=user,
        role=role,
        status=Membership.Status.ACTIVE,
    )
    farm = Farm.objects.create(
        organization=organization, owner=other_user, name="Company Farm"
    )

    assert farm in visible_farms(user)


def test_explicit_farm_assignment_preserves_manager_relationship(
    user, other_user
):
    farm = Farm.objects.create(owner=other_user, name="Assigned Farm")
    assignment = FarmAssignment.objects.create(
        farm=farm, user=user, assigned_by=other_user
    )

    assert farm.managers.get() == user
    assert assignment in user.farm_assignments.all()
    assert farm in visible_farms(user)


def test_survey_links_products_to_optional_flight(user, farm, tmp_path):
    flight = Flight.objects.create(owner=user, name="Capture")
    flight.farms.add(farm)
    survey = Operation.objects.create(
        farm=farm, flight=flight, name="December survey"
    )
    kind = ProductKind.objects.create(
        code="ndvi-test", name="NDVI", data_type=ProductKind.DataType.RASTER
    )
    product = Product.objects.create(
        operation=survey,
        kind=kind,
        name="NDVI",
        output_file="products/test/ndvi.tif",
    )

    assert product.operation.flight == flight
    assert product.operation.farm == farm
    assert product.is_raster


def test_tree_counts_and_revisions_record_editor(user, farm):
    tree = create_tree(
        farm=farm,
        location=Point(121.0, 14.0, srid=4326),
        edited_by=user,
        reason="Initial detection",
    )
    revise_tree(
        tree,
        edited_by=user,
        status=Tree.Status.INACTIVE,
        reason="Verified missing",
    )

    tree.refresh_from_db()
    assert tree.current_version == 2
    assert tree.status == Tree.Status.INACTIVE
    assert list(tree.revisions.values_list("version", flat=True)) == [1, 2]
    assert tree.revisions.latest("version").edited_by == user
    assert tree_counts(farm) == {"total": 1, "active": 0, "inactive": 1}


def test_api_farm_list_is_scoped(client, user, other_user):
    assigned = Farm.objects.create(owner=other_user, name="Visible")
    FarmAssignment.objects.create(farm=assigned, user=user)
    Farm.objects.create(owner=other_user, name="Hidden")
    client.force_login(user)

    response = client.get("/api/farms/")

    assert response.status_code == 200
    assert [item["name"] for item in response.json()] == ["Visible"]


def test_api_write_requires_staff(client, user, farm):
    client.force_login(user)

    response = client.patch(
        f"/api/farms/{farm.pk}/",
        {"name": "Changed"},
        content_type="application/json",
    )

    assert response.status_code == 403


def test_staff_api_tree_write_creates_revision(client, user, farm):
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    client.force_login(user)

    response = client.post(
        "/api/trees/",
        {
            "farm": str(farm.pk),
            "location": "SRID=4326;POINT (121 14)",
            "status": "active",
            "reason": "API import",
        },
        content_type="application/json",
    )

    assert response.status_code == 201
    tree = Tree.objects.get(pk=response.json()["id"])
    assert tree.revisions.get().edited_by == user
    assert tree.revisions.get().reason == "API import"


def test_api_rejects_flight_that_does_not_cover_survey_farm(
    client, user, farm, other_user
):
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    other_farm = Farm.objects.create(owner=other_user, name="Other")
    flight = Flight.objects.create(owner=user, name="Wrong flight")
    flight.farms.add(other_farm)
    client.force_login(user)

    response = client.post(
        "/api/surveys/",
        {
            "farm": str(farm.pk),
            "flight": str(flight.pk),
            "name": "Invalid survey",
            "operation_type": "general_mapping",
        },
        content_type="application/json",
    )

    assert response.status_code == 400
    assert "flight" in response.json()

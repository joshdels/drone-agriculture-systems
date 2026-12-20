import pytest
from django.utils import timezone

from apps.accounts.models import Membership, Organization
from apps.farms.models import Farm


pytestmark = pytest.mark.django_db


def _add_membership(user, organization, role=Membership.Role.VIEWER):
    return Membership.objects.create(
        user=user,
        organization=organization,
        role=role,
        status=Membership.Status.ACTIVE,
        joined_at=timezone.now(),
    )


def test_staff_portal_home_routes_to_operational_overview(client, user):
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    client.force_login(user)

    response = client.get("/accounts/home/")

    assert response.status_code == 302
    assert response["Location"] == "/overview/"


def test_company_client_routes_to_client_portal(client, user):
    organization = Organization.objects.create(name="Grower Company")
    _add_membership(user, organization)
    client.force_login(user)

    response = client.get("/accounts/home/")

    assert response.status_code == 302
    assert response["Location"] == "/overview/client/"


def test_login_uses_same_form_and_routes_company_client(client, user):
    organization = Organization.objects.create(name="Grower Company")
    _add_membership(user, organization)

    response = client.post(
        "/accounts/login/",
        {"username": user.username, "password": "pw12345!"},
    )

    assert response.status_code == 302
    assert response["Location"] == "/overview/client/"


def test_viewer_sees_only_their_company_farms_and_results(
    client, user, other_user
):
    organization = Organization.objects.create(name="Grower Company")
    other_organization = Organization.objects.create(name="Other Company")
    _add_membership(user, organization)
    visible = Farm.objects.create(
        owner=other_user,
        organization=organization,
        name="Client Farm",
    )
    hidden = Farm.objects.create(
        owner=other_user,
        organization=other_organization,
        name="Secret Farm",
    )
    client.force_login(user)

    response = client.get("/overview/client/")

    assert response.status_code == 200
    assert organization.name.encode() in response.content
    assert visible.name.encode() in response.content
    assert hidden.name.encode() not in response.content
    assert b"Company portal" in response.content


def test_inactive_company_does_not_grant_client_portal_access(client, user):
    organization = Organization.objects.create(
        name="Paused Company", status=Organization.Status.INACTIVE
    )
    _add_membership(user, organization)
    client.force_login(user)

    response = client.get("/accounts/home/")

    assert response.status_code == 302
    assert response["Location"] == "/farms/"


def test_nonstaff_operational_overview_redirects_to_client_portal(
    client, user
):
    organization = Organization.objects.create(name="Grower Company")
    _add_membership(user, organization)
    client.force_login(user)

    response = client.get("/overview/")

    assert response.status_code == 302
    assert response["Location"] == "/overview/client/"

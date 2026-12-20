"""Overview dashboard: access-scoped totals, chart data, offline weather."""
import pytest


@pytest.fixture(autouse=True)
def offline_weather(monkeypatch):
    """Keep the suite offline: never let the dashboard hit Open-Meteo."""
    monkeypatch.setattr(
        "apps.core.services._fetch_weather",
        lambda latitude, longitude: {"available": False},
    )


@pytest.mark.django_db
def test_overview_requires_login(client):
    resp = client.get("/overview/")
    assert resp.status_code == 302


def test_root_renders_public_landing_page(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Turn drone imagery into clear farm decisions" in resp.content
    assert b"Request a demo" in resp.content
    assert b'href="/accounts/login/"' in resp.content


@pytest.mark.django_db
def test_landing_page_links_authenticated_user_to_portal(client, user):
    client.force_login(user)
    resp = client.get("/")
    assert resp.status_code == 200
    assert b'href="/accounts/home/"' in resp.content
    assert b"Open portal" in resp.content


@pytest.mark.django_db
def test_overview_renders_totals_and_chart(client, user, farm, flight, operation):
    user.is_staff = True
    user.save(update_fields=["is_staff"])
    farm.area_hectares = 12.5
    farm.save(update_fields=["area_hectares"])
    client.force_login(user)

    resp = client.get("/overview/")

    assert resp.status_code == 200
    assert b"12.5" in resp.content  # total area covered
    assert b"activity-data" in resp.content  # chart payload present
    assert b"echarts" in resp.content


@pytest.mark.django_db
def test_overview_totals_are_access_scoped(client, user, other_user):
    """A manager's totals exclude farms and flights they cannot see."""
    from apps.core.services import overview_dashboard_data
    from apps.farms.models import Farm
    from apps.flights.models import Flight

    mine = Farm.objects.create(owner=user, name="Mine", area_hectares=10)
    hidden = Farm.objects.create(owner=other_user, name="Hidden", area_hectares=99)
    hidden_flight = Flight.objects.create(owner=other_user, name="Hidden Flight")
    hidden_flight.farms.add(hidden)

    data = overview_dashboard_data(user)

    assert data["metrics"]["farms"] == 1
    assert data["metrics"]["area"] == "10.0"
    assert data["metrics"]["flights"] == 0


@pytest.mark.django_db
def test_activity_series_counts_recent_flights(client, user, farm):
    from datetime import date

    from apps.core.services import overview_dashboard_data
    from apps.flights.models import Flight
    from django.utils import timezone

    today = timezone.localdate()
    f = Flight.objects.create(owner=user, name="Dated", flight_date=today)
    f.farms.add(farm)

    activity = overview_dashboard_data(user)["activity"]

    assert len(activity["labels"]) == 6
    assert activity["labels"][-1] == today.strftime("%b")
    assert activity["flights"][-1] == 1

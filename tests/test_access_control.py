"""Access-control tests: users can only reach their own resources."""
import pytest
from django.test import Client


@pytest.mark.django_db
def test_login_required(client, farm):
    resp = client.get(f"/farms/{farm.pk}/")
    assert resp.status_code == 302  # redirected to login


@pytest.mark.django_db
def test_owner_can_view_farm(client, user, farm):
    client.force_login(user)
    resp = client.get(f"/farms/{farm.pk}/")
    assert resp.status_code == 200


@pytest.mark.django_db
def test_farm_detail_includes_focused_map(client, user, farm, settings):
    from django.contrib.gis.geos import MultiPolygon, Polygon

    settings.MAP_BASE_STYLE_URL = "https://maps.example.test/style.json"
    farm.boundary = MultiPolygon(
        Polygon.from_bbox((122.49, 10.54, 122.55, 10.60)), srid=4326
    )
    farm.save(update_fields=["boundary"])
    client.force_login(user)

    response = client.get(f"/farms/{farm.pk}/")

    assert response.status_code == 200
    assert b'id="farm-detail-map"' in response.content
    assert b"https://maps.example.test/style.json" in response.content
    assert b"122.49" in response.content
    assert b"farm-detail-trees" in response.content


@pytest.mark.django_db
def test_other_user_cannot_view_farm(client, other_user, farm):
    client.force_login(other_user)
    resp = client.get(f"/farms/{farm.pk}/")
    assert resp.status_code == 404


@pytest.mark.django_db
def test_other_user_cannot_view_operation(client, other_user, operation):
    client.force_login(other_user)
    resp = client.get(f"/operations/{operation.pk}/")
    assert resp.status_code == 404


@pytest.mark.django_db
def test_manager_can_view_farm_map(client, user, farm):
    farm.managers.add(user)
    client.force_login(user)

    response = client.get("/farms/?view=map")

    assert response.status_code == 200
    assert farm.name.encode() in response.content
    assert b"maplibre-gl" in response.content


@pytest.mark.django_db
def test_boundary_tile_is_scoped_to_visible_farms(
    client, user, other_user, farm, monkeypatch
):
    from apps.farms.models import Farm

    hidden_farm = Farm.objects.create(owner=other_user, name="Hidden Farm")
    captured = {}

    def fake_tile(farm_ids, zoom, tile_x, tile_y):
        captured["farm_ids"] = set(farm_ids)
        captured["coordinates"] = (zoom, tile_x, tile_y)
        return b"tile"

    monkeypatch.setattr("apps.farms.views.farm_boundary_vector_tile", fake_tile)
    client.force_login(user)

    response = client.get("/farms/tiles/6/53/26.pbf")

    assert response.status_code == 200
    assert response.content == b"tile"
    assert captured["coordinates"] == (6, 53, 26)
    assert set(map(str, captured["farm_ids"])) == {str(farm.id)}
    assert str(hidden_farm.id) not in set(map(str, captured["farm_ids"]))
    assert response["Content-Type"] == "application/vnd.mapbox-vector-tile"


@pytest.mark.django_db
def test_boundary_tile_rejects_invalid_coordinates(client, user):
    client.force_login(user)
    response = client.get("/farms/tiles/2/8/0.pbf")
    assert response.status_code == 404


@pytest.mark.django_db
def test_tree_tile_is_scoped_to_visible_farms(
    client, user, other_user, farm, monkeypatch
):
    from apps.farms.models import Farm

    hidden_farm = Farm.objects.create(owner=other_user, name="Hidden Trees")
    captured = {}

    def fake_tile(farm_ids, zoom, tile_x, tile_y, **options):
        captured["farm_ids"] = set(map(str, farm_ids))
        captured.update(options)
        return b"tree-tile"

    monkeypatch.setattr("apps.farms.views.farm_tree_vector_tile", fake_tile)
    client.force_login(user)

    response = client.get("/farms/tree-tiles/6/53/29.pbf")

    assert response.status_code == 200
    assert response.content == b"tree-tile"
    assert captured["farm_ids"] == {str(farm.pk)}
    assert str(hidden_farm.pk) not in captured["farm_ids"]


@pytest.mark.django_db
def test_boundary_tile_contains_visible_postgis_geometry(client, user, farm):
    from django.contrib.gis.geos import MultiPolygon, Polygon

    farm.boundary = MultiPolygon(
        Polygon.from_bbox((120.95, 15.45, 121.05, 15.55)),
        srid=4326,
    )
    farm.save(update_fields=["boundary"])
    client.force_login(user)

    response = client.get("/farms/tiles/6/53/29.pbf")

    assert response.status_code == 200
    assert response.content


@pytest.mark.django_db
def test_user_can_view_flight_map_with_configured_basemap(
    client, user, flight, settings
):
    settings.MAP_BASE_STYLE_URL = "https://maps.example.test/style.json"
    client.force_login(user)

    response = client.get("/flights/?view=map")

    assert response.status_code == 200
    assert flight.name.encode() in response.content
    assert b"maplibre-gl" in response.content
    assert b"https://maps.example.test/style.json" in response.content
    assert b"tile.openstreetmap.org" not in response.content


@pytest.mark.django_db
def test_flight_tile_is_scoped_to_visible_flights(
    client, user, other_user, flight, monkeypatch
):
    from apps.farms.models import Farm
    from apps.flights.models import Flight

    hidden_farm = Farm.objects.create(owner=other_user, name="Hidden Farm")
    hidden_flight = Flight.objects.create(owner=other_user, name="Hidden Flight")
    hidden_flight.farms.add(hidden_farm)
    captured = {}

    def fake_tile(flight_ids, zoom, tile_x, tile_y):
        captured["flight_ids"] = set(map(str, flight_ids))
        captured["coordinates"] = (zoom, tile_x, tile_y)
        return b"flight-tile"

    monkeypatch.setattr(
        "apps.flights.views.flight_coverage_vector_tile", fake_tile
    )
    client.force_login(user)

    response = client.get("/flights/tiles/6/53/29.pbf")

    assert response.status_code == 200
    assert response.content == b"flight-tile"
    assert captured["coordinates"] == (6, 53, 29)
    assert captured["flight_ids"] == {str(flight.id)}
    assert str(hidden_flight.id) not in captured["flight_ids"]


@pytest.mark.django_db
def test_flight_tile_contains_visible_postgis_coverage(client, user, flight):
    from django.contrib.gis.geos import MultiPolygon, Polygon

    flight.coverage = MultiPolygon(
        Polygon.from_bbox((120.95, 15.45, 121.05, 15.55)),
        srid=4326,
    )
    flight.save(update_fields=["coverage"])
    client.force_login(user)

    response = client.get("/flights/tiles/6/53/29.pbf")

    assert response.status_code == 200
    assert response.content


@pytest.mark.django_db
def test_flight_track_tile_is_scoped(
    client, user, other_user, farm, flight, monkeypatch
):
    from apps.farms.models import Farm
    from apps.flights.models import Flight

    hidden_farm = Farm.objects.create(owner=other_user, name="Hidden Track")
    hidden_flight = Flight.objects.create(owner=other_user, name="Hidden Flight")
    hidden_flight.farms.add(hidden_farm)
    captured = {}

    def fake_tile(flight_ids, zoom, tile_x, tile_y):
        captured["flight_ids"] = set(map(str, flight_ids))
        return b"track-tile"

    monkeypatch.setattr(
        "apps.flights.views.flight_track_vector_tile", fake_tile
    )
    client.force_login(user)

    response = client.get("/flights/track-tiles/6/53/29.pbf")

    assert response.status_code == 200
    assert response.content == b"track-tile"
    assert captured["flight_ids"] == {str(flight.pk)}
    assert str(hidden_flight.pk) not in captured["flight_ids"]


@pytest.mark.django_db
@pytest.mark.parametrize("path", ["/flights/", "/flights/?view=map"])
def test_flight_catalog_hides_unassigned_farm_names(
    client, user, other_user, farm, flight, path
):
    from apps.farms.models import Farm

    hidden_farm = Farm.objects.create(owner=other_user, name="Secret Farm")
    flight.farms.add(hidden_farm)
    client.force_login(user)

    response = client.get(path)

    assert response.status_code == 200
    assert farm.name.encode() in response.content
    assert hidden_farm.name.encode() not in response.content

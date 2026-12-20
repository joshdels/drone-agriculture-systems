import rasterio
import pytest
from django.core.management import call_command

from apps.accounts.models import Organization
from apps.farms.models import Farm
from apps.flights.models import Flight, FlightTrackPoint
from apps.products.models import Product
from apps.trees.models import Tree


pytestmark = pytest.mark.django_db


def test_seed_demo_data_is_repeatable_and_spatially_valid(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path

    call_command("seed_demo_data")
    call_command("seed_demo_data")

    organization = Organization.objects.get(name="Verdant Demo Growers")
    farms = Farm.objects.filter(organization=organization)
    assert farms.count() == 3
    assert Flight.objects.filter(farms__in=farms).distinct().count() == 3
    assert Product.objects.filter(operation__farm__in=farms).count() == 9
    assert Tree.objects.filter(farm__in=farms).count() == 33
    assert FlightTrackPoint.objects.filter(
        flight__farms__in=farms
    ).distinct().count() == 36

    for product in Product.objects.filter(
        operation__farm__in=farms,
        kind__data_type="raster",
    ):
        farm_extent = product.operation.farm.boundary.extent
        raster_bounds = product.spatial_metadata["bounds"]
        assert farm_extent[0] < raster_bounds[0] < raster_bounds[2] < farm_extent[2]
        assert farm_extent[1] < raster_bounds[1] < raster_bounds[3] < farm_extent[3]
        with rasterio.open(product.output_file.path) as dataset:
            assert dataset.crs.to_epsg() == 4326
            assert (dataset.width, dataset.height) == (32, 32)


def test_seeded_tree_and_flight_track_tiles_render(settings, tmp_path, client):
    settings.MEDIA_ROOT = tmp_path
    call_command("seed_demo_data")
    user = Organization.objects.get(
        name="Verdant Demo Growers"
    ).created_by
    client.force_login(user)

    tree_response = client.get("/farms/tree-tiles/0/0/0.pbf")
    track_response = client.get("/flights/track-tiles/0/0/0.pbf")

    assert tree_response.status_code == 200
    assert tree_response.content
    assert track_response.status_code == 200
    assert track_response.content

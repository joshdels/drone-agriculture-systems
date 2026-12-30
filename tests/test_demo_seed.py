import rasterio
import pytest
from django.core.files.base import ContentFile
from django.core.management import call_command

from apps.accounts.models import Organization
from apps.farms.models import Farm
from apps.flights.models import Flight, FlightTrackPoint
from apps.operations.models import Operation
from apps.products.models import Product
from apps.trees.models import Tree


pytestmark = pytest.mark.django_db


def test_seed_demo_data_is_repeatable_and_spatially_valid(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.DEBUG = True

    call_command("seed_demo_data")
    call_command("seed_demo_data")

    organization = Organization.objects.get(name="Verdant Demo Growers")
    farms = Farm.objects.filter(organization=organization)
    assert farms.count() == 3
    assert Flight.objects.filter(farms__in=farms).distinct().count() == 3
    assert Product.objects.filter(operation__farm__in=farms).count() == 12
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
            expected = 3 if product.product_type == "rgb" else 1
            assert dataset.count == expected
        assert product.current_asset.sha256


def test_reseed_replaces_fake_rasters_on_redeploy(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.DEBUG = True
    call_command("seed_demo_data")
    survey = Operation.objects.get(name="Demo Survey 1")
    fake = Product.objects.create(
        operation=survey,
        name="NDVI demo raster",
        product_type=Product.Type.NDVI,
        output_file=ContentFile(b"noise", name="ndvi.tif"),
        spatial_metadata={"demo": True},
    )
    tree = Tree.objects.filter(farm=survey.farm).first()
    Tree.objects.filter(pk=tree.pk).update(source_product=fake)
    stale = Product.objects.get(operation=survey, name="RGB demo raster")
    stale.spatial_metadata = {**stale.spatial_metadata, "bands": 1}
    stale.save(update_fields=["spatial_metadata"])

    call_command("seed_demo_data", skip_if_exists=True)

    assert not Product.objects.filter(pk__in=[fake.pk, stale.pk]).exists()
    assert survey.products.count() == 4
    tree.refresh_from_db()
    assert tree.source_product.product_type == Product.Type.TREE_COUNT


def test_seeded_tree_and_flight_track_tiles_render(settings, tmp_path, client):
    settings.MEDIA_ROOT = tmp_path
    settings.DEBUG = True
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

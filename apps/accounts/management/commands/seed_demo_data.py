from datetime import date
from datetime import timedelta

import numpy as np
from django.contrib.auth import get_user_model
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds

from apps.accounts.models import Membership, Organization
from apps.farms.models import Farm, FarmAssignment
from apps.flights.models import Flight, FlightTrackPoint
from apps.operations.models import Operation
from apps.products.models import Product, ProductKind
from apps.trees.models import Tree
from apps.trees.services import create_tree


class Command(BaseCommand):
    help = "Seed three mapped demo farms with flights, products, and trees."

    def add_arguments(self, parser):
        parser.add_argument(
            "--skip-if-exists",
            action="store_true",
            help=(
                "Exit without seeding if the demo organization already "
                "has farms (safe to run on every deploy)."
            ),
        )

    FARMS = [
        ("Demo Mango Farm", "Guimaras", "Mango", (122.52, 10.57)),
        ("Demo Coconut Farm", "Laguna", "Coconut", (121.22, 14.17)),
        ("Demo Cacao Farm", "Davao del Sur", "Cacao", (125.35, 6.75)),
    ]

    def handle(self, *args, **options):
        # Always ensure the demo accounts exist with known passwords, even
        # when the farm/product/tree seed is skipped below. This way a deploy
        # can always sign in as demo_admin / demo_manager.
        admin, _ = get_user_model().objects.get_or_create(
            username="demo_admin",
            defaults={"is_staff": True, "is_superuser": True},
        )
        admin.is_staff = True
        admin.is_superuser = True
        admin.set_password("demo12345!")
        admin.save()

        # Convenience superuser so a deploy can always sign in as
        # admin / admin12345! without the demo_ prefix.
        plain_admin, _ = get_user_model().objects.get_or_create(
            username="admin",
            defaults={"is_staff": True, "is_superuser": True},
        )
        plain_admin.is_staff = True
        plain_admin.is_superuser = True
        plain_admin.set_password("admin12345!")
        plain_admin.save()

        manager, _ = get_user_model().objects.get_or_create(
            username="demo_manager"
        )
        manager.set_password("demo12345!")
        manager.save()

        organization, _ = Organization.objects.get_or_create(
            name="Verdant Demo Growers", defaults={"created_by": admin}
        )
        Membership.objects.update_or_create(
            organization=organization,
            user=admin,
            defaults={
                "role": Membership.Role.OWNER,
                "status": Membership.Status.ACTIVE,
                "joined_at": timezone.now(),
            },
        )
        Membership.objects.update_or_create(
            organization=organization,
            user=manager,
            defaults={
                "role": Membership.Role.MANAGER,
                "status": Membership.Status.ACTIVE,
                "invited_by": admin,
                "joined_at": timezone.now(),
            },
        )

        if options.get("skip_if_exists") and organization.farms.exists():
            self.stdout.write(
                "Demo farms already present; accounts ensured, "
                "skipping farm/product/tree seed."
            )
            self.stdout.write("Login: demo_admin / demo12345!")
            self.stdout.write("Manager: demo_manager / demo12345!")
            return

        kinds = self._product_kinds()
        for index, (name, location, crop, center) in enumerate(self.FARMS, 1):
            farm = self._farm(
                organization, admin, manager, name, location, crop, center
            )
            flight = self._flight(admin, farm, index)
            self._flight_track(flight, center)
            survey = self._survey(farm, flight, index)
            self._raster_product(survey, kinds["rgb"], "RGB", center, index)
            self._raster_product(
                survey, kinds["ndvi"], "NDVI", center, index + 10
            )
            tree_product = self._tree_product(survey, kinds["tree_count"])
            self._trees(farm, tree_product, admin, center)
            self.stdout.write(
                f"  {farm.name}: 3 products, {farm.trees.count()} trees"
            )

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write("Login: demo_admin / demo12345!")
        self.stdout.write("Manager: demo_manager / demo12345!")

    def _product_kinds(self):
        definitions = {
            "rgb": ("RGB raster", ProductKind.DataType.RASTER),
            "ndvi": ("NDVI raster", ProductKind.DataType.RASTER),
            "tree_count": (
                "Tree-count result", ProductKind.DataType.POINTS
            ),
        }
        return {
            code: ProductKind.objects.update_or_create(
                code=code,
                defaults={"name": name, "data_type": data_type},
            )[0]
            for code, (name, data_type) in definitions.items()
        }

    def _farm(self, organization, admin, manager, name, location, crop, center):
        x, y = center
        polygon = Polygon.from_bbox((x - 0.025, y - 0.025, x + 0.025, y + 0.025))
        boundary = MultiPolygon(polygon, srid=4326)
        farm, _ = Farm.objects.update_or_create(
            organization=organization,
            name=name,
            defaults={
                "owner": admin,
                "owner_name": "Verdant Demo Growers",
                "location": location,
                "crop_type": crop,
                "area_hectares": 3000,
                "boundary": boundary,
            },
        )
        FarmAssignment.objects.update_or_create(
            farm=farm,
            user=manager,
            defaults={"assigned_by": admin, "is_active": True},
        )
        return farm

    def _flight(self, admin, farm, index):
        statuses = [
            Flight.Status.PLANNED,
            Flight.Status.PROCESSING,
            Flight.Status.DELIVERED,
        ]
        flight, _ = Flight.objects.update_or_create(
            owner=admin,
            name=f"Demo Flight {index}",
            defaults={
                "flight_date": date.today(),
                "status": statuses[index - 1],
                "drone_model": "Demo Multispectral UAV",
                "sensor_type": "RGB + multispectral",
                "flight_altitude": 100,
                "coverage": farm.boundary,
                "coverage_hectares": farm.area_hectares,
            },
        )
        flight.farms.add(farm)
        return flight

    def _flight_track(self, flight, center):
        x, y = center
        offsets = [
            (-0.018, -0.016), (-0.010, -0.014), (0.000, -0.012),
            (0.012, -0.010), (0.016, -0.003), (0.010, 0.003),
            (0.000, 0.005), (-0.012, 0.007), (-0.016, 0.014),
            (-0.005, 0.016), (0.008, 0.015), (0.017, 0.012),
        ]
        started_at = timezone.now() - timedelta(minutes=len(offsets))
        for sequence, (dx, dy) in enumerate(offsets, 1):
            FlightTrackPoint.objects.update_or_create(
                flight=flight,
                sequence=sequence,
                defaults={
                    "location": Point(x + dx, y + dy, srid=4326),
                    "captured_at": started_at + timedelta(minutes=sequence),
                    "altitude": 95 + (sequence % 4) * 2,
                },
            )

    def _survey(self, farm, flight, index):
        return Operation.objects.update_or_create(
            farm=farm,
            name=f"Demo Survey {index}",
            defaults={
                "flight": flight,
                "operation_type": Operation.Type.TREE_INVENTORY,
                "operation_date": date.today(),
                "description": "Seeded imagery and tree inventory.",
            },
        )[0]

    def _raster_product(self, survey, kind, label, center, seed):
        product, created = Product.objects.get_or_create(
            operation=survey,
            kind=kind,
            name=f"{label} demo raster",
            defaults={
                "product_type": (
                    Product.Type.RGB if label == "RGB" else Product.Type.NDVI
                ),
                "crs": "EPSG:4326",
            },
        )
        if (
            created
            or not product.output_file
            or not product.output_file.storage.exists(product.output_file.name)
        ):
            content, bounds = self._geotiff(center, seed, label == "NDVI")
            product.output_file.save(
                f"{label.lower()}-demo.tif", ContentFile(content), save=False
            )
            product.file_size = len(content)
            product.spatial_metadata = {
                "bounds": bounds,
                "width": 32,
                "height": 32,
                "bands": 1,
                "demo": True,
            }
            product.save()
        return product

    def _tree_product(self, survey, kind):
        product, created = Product.objects.get_or_create(
            operation=survey,
            kind=kind,
            name="Tree-count demo result",
            defaults={"product_type": Product.Type.TREE_COUNT},
        )
        if (
            created
            or not product.output_file
            or not product.output_file.storage.exists(product.output_file.name)
        ):
            content = b'{"type":"FeatureCollection","features":[]}'
            product.output_file.save(
                "tree-count-demo.geojson", ContentFile(content), save=False
            )
            product.file_size = len(content)
            product.spatial_metadata = {"demo": True, "format": "GeoJSON"}
            product.save()
        return product

    def _trees(self, farm, source_product, editor, center):
        offsets = [
            (-0.012, -0.010), (-0.004, -0.009), (0.005, -0.008),
            (0.013, -0.006), (-0.011, 0.000), (-0.003, 0.001),
            (0.006, 0.002), (0.014, 0.004), (-0.009, 0.010),
            (0.000, 0.011), (0.010, 0.012),
        ]
        existing = farm.trees.count()
        for index, (dx, dy) in enumerate(offsets[existing:], existing):
            status = (
                Tree.Status.INACTIVE if index in {3, 8} else Tree.Status.ACTIVE
            )
            create_tree(
                farm=farm,
                location=Point(center[0] + dx, center[1] + dy, srid=4326),
                status=status,
                source_product=source_product,
                edited_by=editor,
                reason="Seeded demo tree inventory",
            )

    def _geotiff(self, center, seed, ndvi):
        x, y = center
        bounds = (x - 0.02, y - 0.02, x + 0.02, y + 0.02)
        rng = np.random.default_rng(seed)
        if ndvi:
            data = rng.uniform(-0.2, 0.9, (32, 32)).astype("float32")
            dtype = "float32"
            nodata = -9999.0
        else:
            data = rng.integers(20, 230, (32, 32), dtype=np.uint8)
            dtype = "uint8"
            nodata = 0
        profile = {
            "driver": "GTiff",
            "height": 32,
            "width": 32,
            "count": 1,
            "dtype": dtype,
            "crs": "EPSG:4326",
            "transform": from_bounds(*bounds, 32, 32),
            "nodata": nodata,
            "compress": "deflate",
        }
        with MemoryFile() as memory:
            with memory.open(**profile) as dataset:
                dataset.write(data, 1)
            content = memory.read()
        return content, list(bounds)

import os
from datetime import date
from datetime import timedelta

import numpy as np
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds

from apps.accounts.models import Membership, Organization
from apps.farms.models import Farm, FarmAssignment
from apps.flights.models import Flight, FlightTrackPoint
from apps.operations.models import Operation
from apps.products.models import (
    BandDeclaration,
    Product,
    ProductAsset,
    ProductKind,
)
from apps.products.services import (
    backfill_original_asset,
    ingest_upload,
)
from apps.trees.models import Tree, TreeRevision
from apps.trees.services import create_tree


class Command(BaseCommand):
    help = "Seed three mapped demo farms with flights, products, and trees."

    def add_arguments(self, parser):
        parser.add_argument(
            "--skip-if-exists",
            action="store_true",
            help=(
                "Exit without seeding if the demo organization already "
                "has farms."
            ),
        )
        parser.add_argument(
            "--allow-production",
            action="store_true",
            help="Run even though DEBUG is off.",
        )

    FARMS = [
        ("Demo Mango Farm", "Guimaras", "Mango", (122.52, 10.57)),
        ("Demo Coconut Farm", "Laguna", "Coconut", (121.22, 14.17)),
        ("Demo Cacao Farm", "Davao del Sur", "Cacao", (125.35, 6.75)),
    ]

    # code -> (label, band count). All values are synthetic test patterns.
    DEMO_RASTERS = {
        "rgb": ("RGB", 3),
        "dsm": ("DSM", 1),
        "dtm": ("DTM", 1),
    }
    # Earlier seeds wrote random noise labelled as a crop index.
    RETIRED_RASTERS = ["NDVI demo raster"]

    def handle(self, *args, **options):
        if not (settings.DEBUG or options.get("allow_production")):
            raise CommandError(
                "seed_demo_data is for development. With DEBUG off, pass "
                "--allow-production to run it anyway."
            )
        admin = self._account(
            "demo_admin", "SEED_ADMIN_PASSWORD",
            is_staff=True, is_superuser=True,
        )
        manager = self._account("demo_manager", "SEED_MANAGER_PASSWORD")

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
            self._repair_existing(organization, admin)
            self.stdout.write(
                "Demo farms already present; accounts ensured, "
                "skipping farm/product/tree seed."
            )
            return

        kinds = self._product_kinds()
        for index, (name, location, crop, center) in enumerate(self.FARMS, 1):
            farm = self._farm(
                organization, admin, manager, name, location, crop, center
            )
            flight = self._flight(admin, farm, index)
            self._flight_track(flight, center)
            survey = self._survey(farm, flight, index)
            tree_product = self._tree_product(survey, kinds["tree_count"])
            self._trees(farm, tree_product, admin, center)
            self._rasters(admin, survey, kinds, center, index)
            self.stdout.write(
                f"  {farm.name}: {survey.products.count()} products, "
                f"{farm.trees.count()} trees"
            )

        self.stdout.write(self.style.SUCCESS("Demo data ready."))

    def _account(self, username, password_env, **flags):
        """Get or create a demo account. Existing ones are left untouched."""
        User = get_user_model()
        user = User.objects.filter(username=username).first()
        if user:
            return user
        # None gives an unusable password.
        password = os.environ.get(password_env) or None
        if password is None:
            self.stdout.write(
                f"  {username}: no password; set {password_env} or use "
                "changepassword."
            )
        return User.objects.create_user(
            username=username, password=password, **flags
        )

    def _product_kinds(self):
        definitions = {
            "rgb": ("RGB raster", ProductKind.DataType.RASTER),
            "dsm": ("Digital Surface Model", ProductKind.DataType.RASTER),
            "dtm": ("Digital Terrain Model", ProductKind.DataType.RASTER),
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

    def _repair_existing(self, organization, admin):
        """Replace fake rasters left by earlier seeds on a redeploy."""
        kinds = self._product_kinds()
        for index, (name, _, _, center) in enumerate(self.FARMS, 1):
            survey = Operation.objects.filter(
                farm__organization=organization,
                farm__name=name,
                name=f"Demo Survey {index}",
            ).first()
            if survey:
                self._rasters(admin, survey, kinds, center, index)

    def _rasters(self, admin, survey, kinds, center, index):
        for product in survey.products.filter(
            name__in=self.RETIRED_RASTERS,
            spatial_metadata__demo=True,
        ):
            self._discard(product)
        for code, (label, bands) in self.DEMO_RASTERS.items():
            self._raster_product(
                admin, survey, kinds[code], label, bands, center, index
            )

    def _raster_product(
        self, admin, survey, kind, label, bands, center, seed
    ):
        name = f"{label} demo raster"
        existing = Product.objects.filter(operation=survey, name=name).first()
        if existing:
            if not self._is_stale(existing, bands):
                return
            if not self._discard(existing):
                return
        content, bounds = self._geotiff(center, seed, label)
        product = ingest_upload(
            admin,
            survey,
            SimpleUploadedFile(f"{label.lower()}-demo.tif", content),
            name=name,
            kind=kind,
            product_type=kind.code,
        )
        product.spatial_metadata = {
            **product.spatial_metadata,
            "bounds": bounds,
            "bands": bands,
            "demo": True,
        }
        product.save(update_fields=["spatial_metadata"])

    def _is_stale(self, product, bands):
        """A seeded (never a user's) raster that is wrong or missing."""
        if not product.spatial_metadata.get("demo"):
            return False
        stored = product.output_file
        return (
            product.spatial_metadata.get("bands") != bands
            or not stored
            or not stored.storage.exists(stored.name)
        )

    def _discard(self, product):
        """Remove one seeded product and its files. Keeps reviewed ones."""
        if (
            product.qc_reviews.exists()
            or product.validation_runs.exists()
            or product.processing_requests.exists()
        ):
            self.stdout.write(f"  keeping {product.pk}: it has history")
            return False
        files = [product.output_file, product.preview_file]
        files += [asset.file for asset in product.assets.all()]
        files += [run.result_file for run in product.analyses.all()]
        stored = {(f.storage, f.name) for f in files if f}
        with transaction.atomic():
            self._repoint_trees(product)
            product.analyses.all().delete()
            Product.objects.filter(pk=product.pk).update(
                current_asset=None,
                approved_asset=None,
                review_status=Product.ReviewStatus.NOT_SUBMITTED,
            )
            assets = ProductAsset.objects.filter(product=product)
            BandDeclaration.objects.filter(asset__in=assets).delete()
            assets.update(source_asset=None)
            assets.delete()
            Product.objects.get(pk=product.pk).delete()
        for storage, name in stored:
            storage.delete(name)
        return True

    def _repoint_trees(self, product):
        """Trees protect their source: move them to the tree inventory."""
        replacement = (
            Product.objects.filter(
                operation=product.operation,
                product_type=Product.Type.TREE_COUNT,
            )
            .exclude(pk=product.pk)
            .first()
        )
        for model in (Tree, TreeRevision):
            model.objects.filter(source_product=product).update(
                source_product=replacement
            )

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
        backfill_original_asset(product)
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

    def _geotiff(self, center, seed, label):
        x, y = center
        bounds = (x - 0.02, y - 0.02, x + 0.02, y + 0.02)
        rng = np.random.default_rng(seed)
        if label == "RGB":
            data = np.stack([
                rng.integers(low, high, (32, 32), dtype=np.uint8)
                for low, high in ((60, 140), (90, 200), (40, 110))
            ])
            extra = {"nodata": 0, "photometric": "RGB"}
        else:
            # A gentle synthetic hill; the DSM adds canopy height on top.
            rows, cols = np.mgrid[0:32, 0:32]
            ground = 40 + seed + 0.4 * rows + 0.2 * cols
            if label == "DSM":
                ground = ground + rng.uniform(0, 8, ground.shape)
            data = ground.astype("float32")[np.newaxis]
            extra = {"nodata": -9999.0}
        profile = {
            "driver": "GTiff",
            "height": 32,
            "width": 32,
            "count": data.shape[0],
            "dtype": data.dtype.name,
            "crs": "EPSG:4326",
            "transform": from_bounds(*bounds, 32, 32),
            "compress": "deflate",
            **extra,
        }
        with MemoryFile() as memory:
            with memory.open(**profile) as dataset:
                dataset.write(data)
            content = memory.read()
        return content, list(bounds)

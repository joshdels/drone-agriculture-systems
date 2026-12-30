from django.core.management.base import BaseCommand

from apps.products.models import Product, ProductAsset
from apps.products.services import backfill_original_asset


class Command(BaseCommand):
    help = "Hash existing product originals and register them as assets."

    def handle(self, *args, **options):
        created = failed = 0
        pending = Product.objects.exclude(
            assets__role=ProductAsset.Role.ORIGINAL
        )
        for product in pending.iterator():
            try:
                if backfill_original_asset(product):
                    created += 1
            # Runs at boot under `set -e`: one bad file must not stop it.
            except Exception as exc:
                failed += 1
                self.stderr.write(
                    f"  {product.pk}: {type(exc).__name__}: {exc}"
                )
        self.stdout.write(f"Registered {created} original(s); {failed} failed.")

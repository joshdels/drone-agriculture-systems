"""Composite foreign keys: an asset reference must stay inside its product.

Django cannot express multi-column foreign keys, so these live only in SQL.
Deferred, so rows can be written in any order inside one transaction.
"""
from django.db import migrations

# (table, constraint, referencing columns)
KEYS = [
    ("products_product", "product_current_asset_same_product",
     "id, current_asset_id"),
    ("products_product", "product_approved_asset_same_product",
     "id, approved_asset_id"),
    ("products_validationrun", "validationrun_asset_same_product",
     "product_id, asset_id"),
    ("products_productasset", "asset_source_same_product",
     "product_id, source_asset_id"),
]


def _operation(table, name, columns):
    return migrations.RunSQL(
        sql=(
            f"ALTER TABLE {table} ADD CONSTRAINT {name} "
            f"FOREIGN KEY ({columns}) "
            "REFERENCES products_productasset (product_id, id) "
            "DEFERRABLE INITIALLY DEFERRED;"
        ),
        reverse_sql=f"ALTER TABLE {table} DROP CONSTRAINT {name};",
    )


class Migration(migrations.Migration):

    dependencies = [("products", "0007_withdrawal_and_integrity")]

    operations = [_operation(*key) for key in KEYS]

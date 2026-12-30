"""Stop survey deletion from cascading into catalog products.

State-only for PostgreSQL: on_delete is enforced by Django, not the database.
"""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("operations", "0002_operation_flight"),
        ("products", "0003_productkind_alter_product_product_type_product_kind"),
    ]

    operations = [
        migrations.AlterField(
            model_name="product",
            name="operation",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="products",
                to="operations.operation",
            ),
        ),
    ]

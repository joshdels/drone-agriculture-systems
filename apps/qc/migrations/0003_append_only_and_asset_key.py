"""Database enforcement for QC reviews.

A trigger rejects UPDATE and DELETE (TRUNCATE is left alone so test database
flushing works), and a composite key keeps the reviewed asset inside the
reviewed product.
"""
from django.db import migrations

CREATE_TRIGGER = """
CREATE FUNCTION qc_qcreview_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'qc_qcreview is append-only'
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER qc_qcreview_append_only
    BEFORE UPDATE OR DELETE ON qc_qcreview
    FOR EACH ROW EXECUTE FUNCTION qc_qcreview_append_only();
"""

DROP_TRIGGER = """
DROP TRIGGER qc_qcreview_append_only ON qc_qcreview;
DROP FUNCTION qc_qcreview_append_only();
"""


class Migration(migrations.Migration):

    dependencies = [
        ("qc", "0002_review_integrity"),
        ("products", "0008_same_product_foreign_keys"),
    ]

    operations = [
        migrations.RunSQL(sql=CREATE_TRIGGER, reverse_sql=DROP_TRIGGER),
        migrations.RunSQL(
            sql=(
                "ALTER TABLE qc_qcreview "
                "ADD CONSTRAINT qcreview_asset_same_product "
                "FOREIGN KEY (product_id, asset_id) "
                "REFERENCES products_productasset (product_id, id) "
                "DEFERRABLE INITIALLY DEFERRED;"
            ),
            reverse_sql=(
                "ALTER TABLE qc_qcreview "
                "DROP CONSTRAINT qcreview_asset_same_product;"
            ),
        ),
    ]

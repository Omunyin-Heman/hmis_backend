from django.db import migrations, models
import django.db.models.deletion


def migrate_supplier_data(apps, schema_editor):
    PurchaseOrder = apps.get_model("supply_chain", "PurchaseOrder")
    Supplier = apps.get_model("supply_chain", "Supplier")

    for order in PurchaseOrder.objects.all():
        supplier_name = order.supplier

        if not supplier_name:
            continue

        supplier, _ = Supplier.objects.get_or_create(
            facility=order.facility,
            name=supplier_name,
            defaults={
                "supplier_code": supplier_name[:50],
                "is_active": True,
            },
        )

        order.supplier_temp_id = supplier.id
        order.save(update_fields=["supplier_temp"])


class Migration(migrations.Migration):

    dependencies = [
        ("supply_chain", "0002_supplier"),
    ]

    operations = [
        migrations.AddField(
            model_name="purchaseorder",
            name="supplier_temp",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="supply_chain.supplier",
            ),
        ),

        migrations.RunPython(
            migrate_supplier_data,
            migrations.RunPython.noop,
        ),
    ]
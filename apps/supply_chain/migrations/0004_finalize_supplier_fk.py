from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("supply_chain", "0003_alter_purchaseorder_supplier"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="purchaseorder",
            name="supplier",
        ),

        migrations.RenameField(
            model_name="purchaseorder",
            old_name="supplier_temp",
            new_name="supplier",
        ),
    ]
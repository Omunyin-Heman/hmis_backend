from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("laboratory", "0006_laborderitem_quantity_alter_labtest_normal_range_and_more"),
    ]

    operations = [
        migrations.RunSQL(
            sql=migrations.RunSQL.noop,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]

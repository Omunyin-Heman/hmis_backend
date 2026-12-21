
from django.db import migrations, models


def preserve_existing_ranges(apps, schema_editor):
    LabReferenceRange = apps.get_model(
        "laboratory",
        "LabReferenceRange",
    )

    # Preserve existing application behaviour.
    # This is a compatibility step, not clinical validation.
    LabReferenceRange.objects.all().update(is_approved=True)


class Migration(migrations.Migration):

    dependencies = [
        ("laboratory", "0007_fix_lab_reference_range_parameter"),
    ]

    operations = [
        migrations.AddField(
            model_name="labreferencerange",
            name="is_approved",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Only laboratory-approved reference ranges "
                    "may be used for patient result interpretation."
                ),
            ),
        ),
        migrations.RunPython(
            preserve_existing_ranges,
            migrations.RunPython.noop,
        ),
    ]

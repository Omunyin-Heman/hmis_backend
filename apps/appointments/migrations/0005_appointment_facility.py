from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("appointments", "0004_appointment_encounter"),
        ("core", "0006_facilityletterhead"),
    ]

    operations = [
        migrations.AddField(
            model_name="appointment",
            name="facility",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="appointments",
                to="core.facility",
            ),
        ),
    ]

"""Store coach-defined custom tracking indicators next to the fixed parameters."""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0012_shared_tracking_sheet"),
    ]

    operations = [
        migrations.AddField(
            model_name="studenttrackingconfig",
            name="indicators",
            field=models.JSONField(default=list, verbose_name="شاخص‌های سفارشی"),
        ),
    ]

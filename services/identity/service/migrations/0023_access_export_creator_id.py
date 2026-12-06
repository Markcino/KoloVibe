from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("service", "0022_privacy_lifecycle")]

    operations = [
        migrations.AddField(
            model_name="accessexportpart",
            name="creator_id",
            field=models.UUIDField(blank=True, null=True),
        ),
    ]

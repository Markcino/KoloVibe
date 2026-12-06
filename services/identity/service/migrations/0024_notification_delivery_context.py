from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("service", "0023_access_export_creator_id")]

    operations = [
        migrations.AddField(model_name="notification", name="target_context", field=models.JSONField(default=dict)),
        migrations.AddField(model_name="notification", name="source_context", field=models.JSONField(default=dict)),
    ]

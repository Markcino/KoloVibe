from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("service", "0020_event_replay_record"),
    ]

    operations = [
        migrations.AddField(
            model_name="eventreplayrecord",
            name="attempt_id",
            field=models.UUIDField(blank=True, editable=False, null=True, unique=True),
        ),
        migrations.AddField(
            model_name="eventreplayrecord",
            name="evidence_confirmed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="eventreplayrecord",
            name="evidence_digest",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="eventreplayrecord",
            name="evidence_reference",
            field=models.CharField(blank=True, default="", max_length=160),
        ),
        migrations.AddField(
            model_name="eventreplayrecord",
            name="step_up_digest",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AlterField(
            model_name="eventreplayrecord",
            name="result",
            field=models.CharField(
                choices=[
                    ("pending", "Pending"),
                    ("queued", "Queued through the owning producer"),
                    ("refused", "Refused"),
                    ("unavailable", "Unavailable"),
                    ("recovered", "Recovered before producer contact"),
                ],
                default="pending",
                max_length=12,
            ),
        ),
    ]

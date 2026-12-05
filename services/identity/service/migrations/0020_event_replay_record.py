import uuid

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


CREATE_EVIDENCE = """
CREATE TABLE event_dead_letter_evidence (
    record_digest varchar(64) PRIMARY KEY,
    consumer varchar(16) NOT NULL,
    route varchar(100) NOT NULL,
    event_id char(36) NOT NULL,
    event_type varchar(100) NOT NULL,
    producer varchar(16) NOT NULL,
    event_version integer NOT NULL,
    envelope_digest varchar(64) NOT NULL,
    dead_lettered_at varchar(64) NOT NULL,
    confirmed_at timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("service", "0019_notifications_and_action_bound_step_up"),
    ]

    operations = [
        migrations.CreateModel(
            name="EventReplayRecord",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("producer", models.CharField(max_length=16)),
                ("consumer", models.CharField(max_length=16)),
                ("route", models.CharField(max_length=100)),
                ("event_id", models.UUIDField(db_index=True)),
                ("event_type", models.CharField(max_length=100)),
                ("record_version", models.PositiveSmallIntegerField(default=2)),
                ("event_version", models.PositiveSmallIntegerField()),
                ("envelope_digest", models.CharField(max_length=64)),
                ("reason_code", models.CharField(max_length=64)),
                ("change_ticket", models.CharField(max_length=128)),
                ("action_digest", models.CharField(max_length=64)),
                ("result", models.CharField(
                    choices=[("pending", "Pending"), ("queued", "Queued through the owning producer"),
                             ("refused", "Refused"), ("unavailable", "Unavailable")],
                    default="pending", max_length=12)),
                ("requested_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("actor", models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT, related_name="event_replays", to="service.account")),
            ],
            options={
                "indexes": [
                    models.Index(fields=["producer", "event_id", "requested_at"], name="identity_replay_lookup"),
                ],
            },
        ),
        migrations.RunSQL(CREATE_EVIDENCE, "DROP TABLE event_dead_letter_evidence;"),
        migrations.RunSQL(
            "CREATE INDEX identity_dead_letter_event_lookup "
            "ON event_dead_letter_evidence (consumer, event_id, envelope_digest);",
            "DROP INDEX identity_dead_letter_event_lookup;",
        ),
    ]

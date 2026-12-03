"""The business-event inbox (P9-F2a). Its rows are append-only like the ledger they point at (INV-02): the
PostgreSQL trigger reuses finance_refuse_change() from 0003, and SQLite gets the same refusal for tests."""

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models

POSTGRES = ("CREATE TRIGGER finance_business_event_append_only BEFORE UPDATE OR DELETE ON service_businessevent "
            "FOR EACH ROW EXECUTE FUNCTION finance_refuse_change();")


def forwards(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(POSTGRES)
        return
    for operation in ("UPDATE", "DELETE"):
        schema_editor.execute(f"CREATE TRIGGER finance_service_businessevent_no_{operation.lower()} BEFORE {operation} "
                              f"ON service_businessevent BEGIN SELECT RAISE(ABORT, 'finance inbox is append-only'); END")


def backwards(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("DROP TRIGGER finance_business_event_append_only ON service_businessevent;")
        return
    for operation in ("UPDATE", "DELETE"):
        schema_editor.execute(f"DROP TRIGGER finance_service_businessevent_no_{operation.lower()}")


class Migration(migrations.Migration):

    dependencies = [
        ("service", "0003_append_only_ledger"),
    ]

    operations = [
        migrations.CreateModel(
            name="BusinessEvent",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("producer", models.CharField(max_length=32)),
                ("event_id", models.UUIDField()),
                ("type", models.CharField(max_length=64)),
                ("version", models.PositiveSmallIntegerField()),
                ("payload_digest", models.CharField(max_length=64)),
                (
                    "received_at",
                    models.DateTimeField(default=django.utils.timezone.now),
                ),
                (
                    "journal",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="business_event",
                        to="service.journal",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("producer", "event_id"), name="fin_business_event_once"
                    )
                ],
            },
        ),
        migrations.RunPython(forwards, backwards),
    ]

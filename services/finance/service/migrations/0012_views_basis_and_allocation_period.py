"""P5-02 (#314), DEC-P2-27 O11: the creator-pool basis is finalized qualified views per creator, never Points.

- Adds the qualified-views snapshot (announced by a signed Engagement event), its verified load and its rows. All
  three are append-only, like every other Finance input.
- An allocation run now names its closed calendar-month ledger period and its views snapshot instead of a Points
  snapshot, records the hold on the new allocations (`hold_days`, `hold_until`), and is unique per period and
  currency.

No allocation run can exist before this migration: every run was refused by the engine (allocation.py, slice 1).
The migration still refuses to run if one does, because changing a run's basis needs a reviewed data migration; it
never rewrites or deletes a figure. On SQLite (tests only) altering a table rebuilds it and drops its triggers, so
the append-only triggers of `service_allocationrun` are installed again here; PostgreSQL keeps them through ALTER.
"""
import uuid
from datetime import datetime, timezone as dt_timezone

import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models

NEW_APPEND_ONLY = ("service_viewssnapshot", "service_viewssnapshotload", "service_viewssnapshotrow")
REBUILT_ON_SQLITE = ("service_allocationrun",)


def refuse_existing_runs(apps, schema_editor):
    if apps.get_model("service", "AllocationRun").objects.exists():
        raise RuntimeError("Allocation runs exist; changing their basis needs a reviewed data migration")


def _sqlite(table, operation):
    return (f"CREATE TRIGGER finance_{table}_no_{operation.lower()} BEFORE {operation} ON {table} "
            "BEGIN SELECT RAISE(ABORT, 'finance record is append-only'); END")


def _triggers(vendor, tables):
    statements = []
    for table in tables:
        if vendor == "postgresql":
            statements.append((f"CREATE TRIGGER finance_{table}_append_only BEFORE UPDATE OR DELETE ON {table} "
                               "FOR EACH ROW EXECUTE FUNCTION finance_refuse_change();",
                               f"DROP TRIGGER finance_{table}_append_only ON {table};"))
            continue
        for operation in ("UPDATE", "DELETE"):
            statements.append((_sqlite(table, operation),
                               f"DROP TRIGGER IF EXISTS finance_{table}_no_{operation.lower()}"))
    return statements


def forwards(apps, schema_editor):
    vendor = schema_editor.connection.vendor
    tables = NEW_APPEND_ONLY + (REBUILT_ON_SQLITE if vendor != "postgresql" else ())
    for create, drop in _triggers(vendor, tables):
        if vendor != "postgresql":
            schema_editor.execute(drop)  # a rebuilt table has none; an unrebuilt one keeps nothing twice
        schema_editor.execute(create)


def restore_rebuilt_triggers(apps, schema_editor):
    """Backwards only, run last: reversing the field changes rebuilt `service_allocationrun` again on SQLite, so its
    0006 triggers are put back before 0006 itself is reversed. PostgreSQL never lost them."""
    vendor = schema_editor.connection.vendor
    if vendor == "postgresql":
        return
    for create, drop in _triggers(vendor, REBUILT_ON_SQLITE):
        schema_editor.execute(drop)
        schema_editor.execute(create)


def backwards(apps, schema_editor):
    vendor = schema_editor.connection.vendor
    for _, drop in reversed(_triggers(vendor, NEW_APPEND_ONLY)):
        schema_editor.execute(drop)


class Migration(migrations.Migration):
    dependencies = [("service", "0011_privacy_message_ledgers")]

    operations = [
        migrations.RunPython(refuse_existing_runs, restore_rebuilt_triggers),
        migrations.CreateModel(
            name="ViewsSnapshot",
            fields=[
                ("snapshot_id", models.UUIDField(primary_key=True, serialize=False)),
                ("period", models.CharField(max_length=7)),
                ("rule_version", models.CharField(max_length=80)),
                ("snapshot_hash", models.CharField(max_length=64)),
                ("announced_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("inbox_event", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT,
                                                     related_name="views_snapshot", to="service.inboxevent")),
            ],
            options={"constraints": [models.UniqueConstraint(fields=("period",),
                                                             name="fin_views_snapshot_period_once")]},
        ),
        migrations.CreateModel(
            name="ViewsSnapshotLoad",
            fields=[
                ("snapshot", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, primary_key=True,
                                                  related_name="load", serialize=False,
                                                  to="service.viewssnapshot")),
                ("row_count", models.PositiveIntegerField()),
                ("total_views", models.BigIntegerField()),
                ("loaded_at", models.DateTimeField(default=django.utils.timezone.now)),
            ],
            options={"constraints": [models.CheckConstraint(condition=models.Q(("total_views__gte", 0)),
                                                            name="fin_views_snapshot_total")]},
        ),
        migrations.CreateModel(
            name="ViewsSnapshotRow",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("creator_account_id", models.UUIDField()),
                ("qualified_views", models.BigIntegerField()),
                ("snapshot", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="rows",
                                               to="service.viewssnapshot")),
            ],
            options={"constraints": [
                models.UniqueConstraint(fields=("snapshot", "creator_account_id"), name="fin_views_row_once"),
                models.CheckConstraint(condition=models.Q(("qualified_views__gt", 0)), name="fin_views_row_positive"),
            ]},
        ),
        migrations.RemoveField(model_name="allocationrun", name="snapshot"),
        # The table is empty (refuse_existing_runs): these one-off defaults are never stored in any row.
        migrations.AddField(
            model_name="allocationrun", name="basis_snapshot",
            field=models.ForeignKey(default=uuid.UUID(int=0), on_delete=django.db.models.deletion.PROTECT,
                                    related_name="runs", to="service.viewssnapshot"),
            preserve_default=False),
        migrations.AddField(
            model_name="allocationrun", name="period",
            field=models.ForeignKey(default=uuid.UUID(int=0), on_delete=django.db.models.deletion.PROTECT,
                                    related_name="allocation_runs", to="service.period"),
            preserve_default=False),
        migrations.AddField(model_name="allocationrun", name="hold_days",
                            field=models.PositiveSmallIntegerField(default=1), preserve_default=False),
        migrations.AddField(model_name="allocationrun", name="hold_until",
                            field=models.DateTimeField(default=datetime(1970, 1, 1, tzinfo=dt_timezone.utc)),
                            preserve_default=False),
        migrations.AddConstraint(
            model_name="allocationrun",
            constraint=models.UniqueConstraint(fields=("period", "currency"), name="fin_allocation_run_period_once")),
        migrations.AddConstraint(
            model_name="allocationrun",
            constraint=models.CheckConstraint(
                condition=models.Q(("hold_days__gt", 0), ("hold_until__gt", models.F("computed_at"))),
                name="fin_allocation_run_hold")),
        migrations.RunPython(forwards, backwards),
    ]

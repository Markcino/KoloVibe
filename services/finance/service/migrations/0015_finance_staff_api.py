"""Issues 314 and 317: the Finance staff API (service/staff_api.py).

Adds the stored answers of staff writes (FinanceStaffIdempotency) and the counted staff requests for the
per-administrator budget (FinanceStaffAttempt), and the `grant_change_list_read` audit kind for the read of pending
grant changes. The Finance runtime role may only SELECT and INSERT both tables (infra/postgres/schema_isolation.sql
names no column of them), and both are append-only in the database itself with the same refusing trigger as the
other Finance evidence tables (finance_refuse_change from migration 0003 on PostgreSQL). No existing row changes.
Changing the audit kind constraint keeps the audit table append-only (see REBUILT_ON_SQLITE).
"""

import django.utils.timezone
from django.db import migrations, models

APPEND_ONLY = ("service_financestaffidempotency", "service_financestaffattempt")
# SQLite rebuilds a table to change a constraint, which drops its triggers; the audit table's 0014 triggers are
# recreated here. PostgreSQL alters the constraint in place and keeps them.
REBUILT_ON_SQLITE = ("service_financeauthorityaudit",)


def _statements(vendor):
    statements = []
    for table in APPEND_ONLY + (() if vendor == "postgresql" else REBUILT_ON_SQLITE):
        if vendor == "postgresql":
            statements.append((f"CREATE TRIGGER finance_{table}_append_only BEFORE UPDATE OR DELETE ON {table} "
                               "FOR EACH ROW EXECUTE FUNCTION finance_refuse_change();",
                               f"DROP TRIGGER finance_{table}_append_only ON {table};"))
            continue
        for operation in ("UPDATE", "DELETE"):
            statements.append((f"CREATE TRIGGER finance_{table}_no_{operation.lower()} BEFORE {operation} ON {table} "
                               "BEGIN SELECT RAISE(ABORT, 'finance record is append-only'); END",
                               f"DROP TRIGGER IF EXISTS finance_{table}_no_{operation.lower()}"))
    return statements


def forwards(apps, schema_editor):
    for create, _ in _statements(schema_editor.connection.vendor):
        schema_editor.execute(create)


def backwards(apps, schema_editor):
    for _, drop in reversed(_statements(schema_editor.connection.vendor)):
        schema_editor.execute(drop)


class Migration(migrations.Migration):

    dependencies = [
        ("service", "0014_finance_authority_and_period_close"),
    ]

    operations = [
        migrations.CreateModel(
            name="FinanceStaffAttempt",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("key_digest", models.CharField(max_length=64)),
                (
                    "attempted_at",
                    models.DateTimeField(default=django.utils.timezone.now),
                ),
            ],
        ),
        migrations.CreateModel(
            name="FinanceStaffIdempotency",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("actor_id", models.UUIDField()),
                ("operation", models.CharField(max_length=40)),
                ("key_digest", models.CharField(max_length=64)),
                ("payload_digest", models.CharField(max_length=64)),
                ("status", models.PositiveSmallIntegerField()),
                ("body", models.JSONField()),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
            ],
        ),
        migrations.RemoveConstraint(
            model_name="financeauthorityaudit",
            name="fin_authority_audit_kind",
        ),
        migrations.AddConstraint(
            model_name="financeauthorityaudit",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "kind__in",
                        (
                            "grant_change_requested",
                            "grant_change_approved",
                            "grant_change_rejected",
                            "grant_list_read",
                            "grant_change_list_read",
                            "period_close_requested",
                            "period_close_approved",
                            "period_list_read",
                        ),
                    )
                ),
                name="fin_authority_audit_kind",
            ),
        ),
        migrations.AddIndex(
            model_name="financestaffattempt",
            index=models.Index(
                fields=["key_digest", "attempted_at"], name="fin_staff_attempt_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="financestaffidempotency",
            constraint=models.UniqueConstraint(
                fields=("actor_id", "operation", "key_digest"),
                name="fin_staff_idempotency_key",
            ),
        ),
        migrations.RunPython(forwards, backwards),
    ]

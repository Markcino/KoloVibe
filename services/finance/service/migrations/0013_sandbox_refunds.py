"""Issue 319 slice B: sandbox refunds, the tickets they name and their outbox facts (DEC-P2-27 O2; DEC-P2-24).

The database refuses what the code never does:

- a refund can never be deleted, and its identity, request digest, payment, kind and amounts never change;
- its state moves only created -> settled or created -> failed, and a settled or failed refund never changes again;
- a refund ticket can never be deleted, its ticket, type and price never change, and `open` only ends;
- a refund fact can never be deleted, only `published_at` is ever set, and once set nothing changes.

On PostgreSQL every trigger calls finance_refuse_change() from 0003; SQLite gets the same refusals for tests. A
frozen column named in an UPDATE (`UPDATE OF`) is refused even when its value is unchanged.
"""

import django.db.models.deletion
import django.db.models.expressions
import django.utils.timezone
import uuid
from django.db import migrations, models


# table -> columns that never change after insert; the row itself is never deleted.
FROZEN = {
    "service_refund": ("id", "payment_id", "order_id", "kind", "reason_code", "policy_id", "request_hash", "provider",
                       "currency", "amount_minor", "organizer_payable_minor", "platform_fee_minor", "created_at"),
    "service_refundticket": ("id", "refund_id", "ticket_id", "ticket_type_id", "unit_price_minor"),
    "service_refundfact": ("id", "type", "refund_id", "aggregate_version", "occurred_at", "data", "payload_hash"),
}
GUARDS = (
    ("service_refund", "state_forward",
     "OLD.state <> NEW.state AND NOT (OLD.state = 'created' AND NEW.state IN ('settled', 'failed'))"),
    ("service_refund", "terminal_final", "OLD.state <> 'created'"),
    ("service_refundticket", "open_only_ends", "NEW.open AND NOT OLD.open"),
    ("service_refundfact", "published_final", "OLD.published_at IS NOT NULL"),
)


def _triggers(vendor):
    """(create, drop) statements for every trigger, for this database vendor."""
    statements = []
    for table, columns in FROZEN.items():
        listed = ", ".join(columns)
        if vendor == "postgresql":
            statements.append((f"CREATE TRIGGER finance_{table}_frozen BEFORE UPDATE OF {listed} OR DELETE ON {table} "
                               "FOR EACH ROW EXECUTE FUNCTION finance_refuse_change();",
                               f"DROP TRIGGER finance_{table}_frozen ON {table};"))
            continue
        statements.append((f"CREATE TRIGGER finance_{table}_frozen BEFORE UPDATE OF {listed} ON {table} "
                           "BEGIN SELECT RAISE(ABORT, 'finance record is immutable'); END",
                           f"DROP TRIGGER finance_{table}_frozen"))
        statements.append((f"CREATE TRIGGER finance_{table}_no_delete BEFORE DELETE ON {table} "
                           "BEGIN SELECT RAISE(ABORT, 'finance record is immutable'); END",
                           f"DROP TRIGGER finance_{table}_no_delete"))
    for table, guard, condition in GUARDS:
        name = f"finance_{table}_{guard}"
        if vendor == "postgresql":
            statements.append((f"CREATE TRIGGER {name} BEFORE UPDATE ON {table} FOR EACH ROW WHEN ({condition}) "
                               "EXECUTE FUNCTION finance_refuse_change();",
                               f"DROP TRIGGER {name} ON {table};"))
            continue
        statements.append((f"CREATE TRIGGER {name} BEFORE UPDATE ON {table} FOR EACH ROW WHEN {condition} "
                           "BEGIN SELECT RAISE(ABORT, 'finance record transition refused'); END",
                           f"DROP TRIGGER {name}"))
    return statements


def forwards(apps, schema_editor):
    for create, _ in _triggers(schema_editor.connection.vendor):
        schema_editor.execute(create)


def backwards(apps, schema_editor):
    for _, drop in reversed(_triggers(schema_editor.connection.vendor)):
        schema_editor.execute(drop)


class Migration(migrations.Migration):

    dependencies = [
        ("service", "0012_views_basis_and_allocation_period"),
    ]

    operations = [
        migrations.CreateModel(
            name="Refund",
            fields=[
                ("id", models.UUIDField(primary_key=True, serialize=False)),
                ("order_id", models.UUIDField()),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("buyer_request", "Buyer request"),
                            ("event_cancellation", "Event cancellation"),
                            ("dispute", "Dispute"),
                        ],
                        max_length=18,
                    ),
                ),
                ("reason_code", models.CharField(max_length=80)),
                ("policy_id", models.UUIDField()),
                ("request_hash", models.CharField(max_length=64)),
                ("provider", models.CharField(default="sandbox", max_length=16)),
                ("currency", models.CharField(max_length=3)),
                ("amount_minor", models.BigIntegerField()),
                ("organizer_payable_minor", models.BigIntegerField()),
                ("platform_fee_minor", models.BigIntegerField()),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("created", "Created"),
                            ("settled", "Settled"),
                            ("failed", "Failed"),
                        ],
                        default="created",
                        max_length=7,
                    ),
                ),
                ("version", models.PositiveIntegerField(default=1)),
                (
                    "failure_class",
                    models.CharField(blank=True, default="", max_length=80),
                ),
                ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("settled_at", models.DateTimeField(blank=True, null=True)),
                (
                    "journal",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="refund",
                        to="service.journal",
                    ),
                ),
                (
                    "payment",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="refunds",
                        to="service.payment",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="RefundFact",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("type", models.CharField(max_length=64)),
                ("aggregate_version", models.PositiveIntegerField()),
                ("occurred_at", models.DateTimeField()),
                ("data", models.JSONField()),
                ("payload_hash", models.CharField(max_length=64)),
                ("published_at", models.DateTimeField(blank=True, null=True)),
                (
                    "refund",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="facts",
                        to="service.refund",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="RefundTicket",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("ticket_id", models.UUIDField()),
                ("ticket_type_id", models.UUIDField()),
                ("unit_price_minor", models.BigIntegerField()),
                ("open", models.BooleanField(default=True)),
                (
                    "refund",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="tickets",
                        to="service.refund",
                    ),
                ),
            ],
        ),
        migrations.AddIndex(
            model_name="refund",
            index=models.Index(
                fields=["payment", "state"], name="fin_refund_payment_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="refund",
            constraint=models.CheckConstraint(
                condition=models.Q(("state__in", ["created", "settled", "failed"])),
                name="fin_refund_state",
            ),
        ),
        migrations.AddConstraint(
            model_name="refund",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("kind__in", ["buyer_request", "event_cancellation", "dispute"])
                ),
                name="fin_refund_kind",
            ),
        ),
        migrations.AddConstraint(
            model_name="refund",
            constraint=models.CheckConstraint(
                condition=models.Q(("provider", "sandbox")),
                name="fin_refund_sandbox_only",
            ),
        ),
        migrations.AddConstraint(
            model_name="refund",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "amount_minor",
                        django.db.models.expressions.CombinedExpression(
                            models.F("organizer_payable_minor"),
                            "+",
                            models.F("platform_fee_minor"),
                        ),
                    ),
                    ("amount_minor__gt", 0),
                    ("organizer_payable_minor__gte", 0),
                    ("platform_fee_minor__gte", 0),
                ),
                name="fin_refund_split",
            ),
        ),
        migrations.AddConstraint(
            model_name="refund",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("kind__in", ["buyer_request", "dispute"]), _negated=True),
                    ("platform_fee_minor", 0),
                    _connector="OR",
                ),
                name="fin_refund_buyer_keeps_fee",
            ),
        ),
        migrations.AddConstraint(
            model_name="refund",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("journal__isnull", False),
                        ("settled_at__isnull", False),
                        ("state", "settled"),
                    ),
                    models.Q(
                        models.Q(("state", "settled"), _negated=True),
                        ("journal__isnull", True),
                    ),
                    _connector="OR",
                ),
                name="fin_refund_journal",
            ),
        ),
        migrations.AddConstraint(
            model_name="refund",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("state", "failed"), _negated=True),
                    models.Q(("failure_class", ""), _negated=True),
                    _connector="OR",
                ),
                name="fin_refund_failure",
            ),
        ),
        migrations.AddIndex(
            model_name="refundfact",
            index=models.Index(
                condition=models.Q(("published_at__isnull", True)),
                fields=["occurred_at", "aggregate_version"],
                name="fin_refund_fact_unpublished",
            ),
        ),
        migrations.AddConstraint(
            model_name="refundfact",
            constraint=models.UniqueConstraint(
                fields=("refund", "aggregate_version"), name="fin_refund_fact_once"
            ),
        ),
        migrations.AddConstraint(
            model_name="refundticket",
            constraint=models.UniqueConstraint(
                condition=models.Q(("open", True)),
                fields=("ticket_id",),
                name="fin_refund_ticket_open_once",
            ),
        ),
        migrations.AddConstraint(
            model_name="refundticket",
            constraint=models.UniqueConstraint(
                fields=("refund", "ticket_id"), name="fin_refund_ticket_once"
            ),
        ),
        migrations.AddConstraint(
            model_name="refundticket",
            constraint=models.CheckConstraint(
                condition=models.Q(("unit_price_minor__gte", 0)),
                name="fin_refund_ticket_price",
            ),
        ),
        migrations.RunPython(forwards, backwards),
    ]

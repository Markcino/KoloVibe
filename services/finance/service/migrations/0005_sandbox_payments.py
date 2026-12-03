"""E5b sandbox payments (DEC-P2-24). The business-event inbox from 0004 is removed with its append-only triggers: the
owner chose on 3 December 2026 that Finance, not Events, records ticket payments, so nothing may post through it. It
was never deployed and holds no rows."""

import django.db.models.deletion
import django.db.models.expressions
import django.utils.timezone
import uuid
from django.db import migrations, models


TABLE = "service_businessevent"


def drop_inbox_triggers(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(f"DROP TRIGGER finance_business_event_append_only ON {TABLE};")
        return
    for operation in ("update", "delete"):
        schema_editor.execute(f"DROP TRIGGER finance_{TABLE}_no_{operation}")


def restore_inbox_triggers(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(f"CREATE TRIGGER finance_business_event_append_only BEFORE UPDATE OR DELETE ON {TABLE} "
                              "FOR EACH ROW EXECUTE FUNCTION finance_refuse_change();")
        return
    for operation in ("UPDATE", "DELETE"):
        schema_editor.execute(f"CREATE TRIGGER finance_{TABLE}_no_{operation.lower()} BEFORE {operation} ON {TABLE} "
                              "BEGIN SELECT RAISE(ABORT, 'finance inbox is append-only'); END")


class Migration(migrations.Migration):

    dependencies = [
        ("service", "0004_business_event_inbox"),
    ]

    operations = [
        migrations.CreateModel(
            name="Payment",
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
                ("order_id", models.UUIDField(unique=True)),
                ("buyer_id", models.UUIDField()),
                ("event_id", models.UUIDField()),
                ("organizer_id", models.UUIDField()),
                ("provider", models.CharField(default="sandbox", max_length=16)),
                ("currency", models.CharField(max_length=3)),
                ("amount_minor", models.BigIntegerField()),
                ("organizer_payable_minor", models.BigIntegerField()),
                ("platform_fee_minor", models.BigIntegerField()),
                ("fee_policy_id", models.UUIDField()),
                ("pricing_snapshot_hash", models.CharField(max_length=64)),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("created", "Created"),
                            ("succeeded", "Succeeded"),
                            ("failed", "Failed"),
                        ],
                        default="created",
                        max_length=9,
                    ),
                ),
                ("version", models.PositiveIntegerField(default=1)),
                ("expires_at", models.DateTimeField()),
                (
                    "failure_code",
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
                        related_name="payment",
                        to="service.journal",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="PaymentFact",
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
                    "payment",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="facts",
                        to="service.payment",
                    ),
                ),
            ],
        ),
        migrations.RunPython(drop_inbox_triggers, restore_inbox_triggers),
        migrations.DeleteModel(
            name="BusinessEvent",
        ),
        migrations.AddIndex(
            model_name="payment",
            index=models.Index(fields=["buyer_id", "id"], name="fin_payment_buyer_idx"),
        ),
        migrations.AddConstraint(
            model_name="payment",
            constraint=models.CheckConstraint(
                condition=models.Q(("state__in", ["created", "succeeded", "failed"])),
                name="fin_payment_state",
            ),
        ),
        migrations.AddConstraint(
            model_name="payment",
            constraint=models.CheckConstraint(
                condition=models.Q(("provider", "sandbox")),
                name="fin_payment_sandbox_only",
            ),
        ),
        migrations.AddConstraint(
            model_name="payment",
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
                name="fin_payment_split",
            ),
        ),
        migrations.AddConstraint(
            model_name="payment",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("journal__isnull", False), ("state", "succeeded")),
                    models.Q(
                        models.Q(("state", "succeeded"), _negated=True),
                        ("journal__isnull", True),
                    ),
                    _connector="OR",
                ),
                name="fin_payment_journal",
            ),
        ),
        migrations.AddConstraint(
            model_name="paymentfact",
            constraint=models.UniqueConstraint(
                fields=("payment", "aggregate_version"), name="fin_payment_fact_once"
            ),
        ),
    ]

"""DEC-P2-30 P6 and P7 (#314): Finance authority grants with two-administrator changes, and period close by a preparer
and a different approver.

Adds the grant change request, its one decision, the grant, its revocation, the period close request and approval,
and the authority audit. The Finance runtime role may only SELECT and INSERT these tables (no column is named in
infra/postgres/schema_isolation.sql), and every table is append-only in the database itself, with the same refusing
trigger as the other Finance evidence tables (finance_refuse_change from migration 0003 on PostgreSQL).
No existing row changes, and nothing here creates a grant: every grant starts from an approved change.

Numbering: main's latest Finance migration is 0012. The unmerged sandbox-refunds PR (#454) also adds a 0013; whichever
merges second renumbers its migration to 0014 and its dependency.
"""

import django.db.models.deletion
import django.utils.timezone
import uuid
from django.db import migrations, models

APPEND_ONLY = ("service_financegrantchange", "service_financegrantdecision", "service_financegrant",
               "service_financegrantrevocation", "service_periodcloserequest", "service_periodcloseapproval",
               "service_financeauthorityaudit")


def _statements(vendor):
    statements = []
    for table in APPEND_ONLY:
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
        ("service", "0012_views_basis_and_allocation_period"),
    ]

    operations = [
        migrations.CreateModel(
            name="FinanceGrant",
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
                ("account_id", models.UUIDField()),
                ("grant", models.CharField(max_length=24)),
                ("environment", models.CharField(default="sandbox", max_length=8)),
                ("granted_at", models.DateTimeField(default=django.utils.timezone.now)),
            ],
        ),
        migrations.CreateModel(
            name="FinanceGrantChange",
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
                (
                    "action",
                    models.CharField(
                        choices=[("grant", "Grant"), ("revoke", "Revoke")], max_length=6
                    ),
                ),
                ("account_id", models.UUIDField()),
                ("grant", models.CharField(max_length=24)),
                ("environment", models.CharField(default="sandbox", max_length=8)),
                ("reason_code", models.CharField(max_length=64)),
                ("requested_by", models.UUIDField()),
                ("request_digest", models.CharField(max_length=64)),
                (
                    "requested_at",
                    models.DateTimeField(default=django.utils.timezone.now),
                ),
            ],
        ),
        migrations.CreateModel(
            name="PeriodCloseApproval",
            fields=[
                (
                    "period",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        primary_key=True,
                        related_name="close_approval",
                        serialize=False,
                        to="service.period",
                    ),
                ),
                ("requested_by", models.UUIDField()),
                ("approved_by", models.UUIDField()),
                (
                    "approved_at",
                    models.DateTimeField(default=django.utils.timezone.now),
                ),
            ],
        ),
        migrations.CreateModel(
            name="PeriodCloseRequest",
            fields=[
                (
                    "period",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        primary_key=True,
                        related_name="close_request",
                        serialize=False,
                        to="service.period",
                    ),
                ),
                ("requested_by", models.UUIDField()),
                (
                    "requested_at",
                    models.DateTimeField(default=django.utils.timezone.now),
                ),
            ],
        ),
        migrations.CreateModel(
            name="FinanceAuthorityAudit",
            fields=[
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("kind", models.CharField(max_length=32)),
                ("actor_id", models.UUIDField()),
                ("subject_type", models.CharField(max_length=16)),
                ("subject_id", models.UUIDField(blank=True, null=True)),
                ("account_id", models.UUIDField(blank=True, null=True)),
                (
                    "detail_digest",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                (
                    "occurred_at",
                    models.DateTimeField(default=django.utils.timezone.now),
                ),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            (
                                "kind__in",
                                (
                                    "grant_change_requested",
                                    "grant_change_approved",
                                    "grant_change_rejected",
                                    "grant_list_read",
                                    "period_close_requested",
                                    "period_close_approved",
                                    "period_list_read",
                                ),
                            )
                        ),
                        name="fin_authority_audit_kind",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            (
                                "subject_type__in",
                                ["grant_change", "grant", "period", "book"],
                            )
                        ),
                        name="fin_authority_audit_subject",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="FinanceGrantRevocation",
            fields=[
                (
                    "grant",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        primary_key=True,
                        related_name="revocation",
                        serialize=False,
                        to="service.financegrant",
                    ),
                ),
                ("revoked_at", models.DateTimeField(default=django.utils.timezone.now)),
            ],
        ),
        migrations.CreateModel(
            name="FinanceGrantDecision",
            fields=[
                (
                    "change",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        primary_key=True,
                        related_name="decision",
                        serialize=False,
                        to="service.financegrantchange",
                    ),
                ),
                (
                    "outcome",
                    models.CharField(
                        choices=[("approved", "Approved"), ("rejected", "Rejected")],
                        max_length=8,
                    ),
                ),
                ("requested_by", models.UUIDField()),
                ("account_id", models.UUIDField()),
                ("decided_by", models.UUIDField()),
                ("decided_at", models.DateTimeField(default=django.utils.timezone.now)),
            ],
        ),
        migrations.AddIndex(
            model_name="financegrantchange",
            index=models.Index(
                fields=["account_id", "grant", "environment"],
                name="fin_grant_change_subject_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="financegrantchange",
            constraint=models.CheckConstraint(
                condition=models.Q(("action__in", ["grant", "revoke"])),
                name="fin_grant_change_action",
            ),
        ),
        migrations.AddConstraint(
            model_name="financegrantchange",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "grant__in",
                        (
                            "fin_preparer",
                            "fin_approver",
                            "fin_releaser",
                            "fin_reconciler",
                            "fin_policy_author",
                            "fin_policy_approver",
                            "fin_auditor",
                            "fin_fraud",
                        ),
                    )
                ),
                name="fin_grant_change_grant",
            ),
        ),
        migrations.AddConstraint(
            model_name="financegrantchange",
            constraint=models.CheckConstraint(
                condition=models.Q(("environment__in", ("sandbox",))),
                name="fin_grant_change_sandbox",
            ),
        ),
        migrations.AddConstraint(
            model_name="financegrantchange",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("requested_by", models.F("account_id")), _negated=True
                ),
                name="fin_grant_change_not_self",
            ),
        ),
        migrations.AddField(
            model_name="financegrant",
            name="change",
            field=models.OneToOneField(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="granted",
                to="service.financegrantchange",
            ),
        ),
        migrations.AddConstraint(
            model_name="periodcloseapproval",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("approved_by", models.F("requested_by")), _negated=True
                ),
                name="fin_period_close_two_people",
            ),
        ),
        migrations.AddField(
            model_name="financegrantrevocation",
            name="change",
            field=models.OneToOneField(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="revoked",
                to="service.financegrantchange",
            ),
        ),
        migrations.AddConstraint(
            model_name="financegrantdecision",
            constraint=models.CheckConstraint(
                condition=models.Q(("outcome__in", ["approved", "rejected"])),
                name="fin_grant_decision_outcome",
            ),
        ),
        migrations.AddConstraint(
            model_name="financegrantdecision",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("decided_by", models.F("requested_by")), _negated=True),
                    models.Q(("decided_by", models.F("account_id")), _negated=True),
                ),
                name="fin_grant_decision_second_administrator",
            ),
        ),
        migrations.AddIndex(
            model_name="financegrant",
            index=models.Index(
                fields=["account_id", "environment"], name="fin_grant_account_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="financegrant",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    (
                        "grant__in",
                        (
                            "fin_preparer",
                            "fin_approver",
                            "fin_releaser",
                            "fin_reconciler",
                            "fin_policy_author",
                            "fin_policy_approver",
                            "fin_auditor",
                            "fin_fraud",
                        ),
                    )
                ),
                name="fin_grant_grant",
            ),
        ),
        migrations.AddConstraint(
            model_name="financegrant",
            constraint=models.CheckConstraint(
                condition=models.Q(("environment__in", ("sandbox",))),
                name="fin_grant_sandbox",
            ),
        ),
        migrations.RunPython(forwards, backwards),
    ]

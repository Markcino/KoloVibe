"""P5-02 (#314): the signed inbox, revenue records, Points snapshots, sharing policy versions and allocation runs.

The database refuses what the code never does (INV-02, FN-R-003, FN-R-030, FN-R-040):

- inbox events, snapshots, their rows and loads, and allocation runs, their lines and revenue links are append-only;
- a revenue record and a policy version can never be deleted, and their identifying and monetary columns (a policy's
  parameters, hash and author) never change;
- a revenue record's state moves only one step forward: recorded -> recognized -> collected -> reconciled;
- a policy version's status moves only draft -> submitted -> approved -> superseded; once approved its approval
  columns (approver, evidence, effective_from, approved_at) never change; superseding sets only `effective_until`;
  a superseded version never changes again.

On PostgreSQL every trigger calls finance_refuse_change() from 0003; SQLite gets the same refusals for tests. A
frozen column named in an UPDATE (`UPDATE OF`) is refused even when its value is unchanged.
"""

import django.db.models.deletion
import django.db.models.expressions
import django.utils.timezone
import uuid
from django.db import migrations, models

APPEND_ONLY = ("service_inboxevent", "service_pointssnapshot", "service_pointssnapshotload", "service_pointssnapshotrow",
               "service_allocationrun", "service_allocationrunrevenue", "service_allocationline")
# table -> columns that can never change after insert; the row itself can never be deleted.
FROZEN = {
    "service_revenuerecord": ("id", "source_class", "producer", "provider_reference", "evidence_id", "evidence_hash",
                              "currency", "amount_minor", "inbox_event_id", "recorded_at"),
    "service_sharingpolicyversion": ("id", "label", "environment", "parameters", "content_hash", "author_id",
                                     "created_at"),
}
REVENUE_STEPS = (("recorded", "recognized"), ("recognized", "collected"), ("collected", "reconciled"))
POLICY_STEPS = (("draft", "submitted"), ("submitted", "approved"), ("approved", "superseded"))
APPROVAL_COLUMNS = ("approver_id", "independent_evidence_ref", "effective_from", "approved_at")


def _steps(column, steps):
    allowed = " OR ".join(f"(OLD.{column} = '{old}' AND NEW.{column} = '{new}')" for old, new in steps)
    return f"OLD.{column} <> NEW.{column} AND NOT ({allowed})"


def _changed(columns, vendor):
    differs = "IS DISTINCT FROM" if vendor == "postgresql" else "IS NOT"
    return "(" + " OR ".join(f"OLD.{column} {differs} NEW.{column}" for column in columns) + ")"


def _guards(vendor):
    """(table, name, condition) for every conditional refusal."""
    policy = "service_sharingpolicyversion"
    return (
        ("service_revenuerecord", "state_forward", _steps("state", REVENUE_STEPS)),
        (policy, "status_forward", _steps("status", POLICY_STEPS)),
        # Approved or superseded: the approval itself is fixed.
        (policy, "approval_frozen",
         f"OLD.status IN ('approved', 'superseded') AND {_changed(APPROVAL_COLUMNS, vendor)}"),
        # Only superseding sets the end; nothing changes after that.
        (policy, "window_frozen",
         f"{_changed(('effective_until',), vendor)} AND NOT (OLD.status = 'approved' AND NEW.status = 'superseded')"),
        (policy, "superseded_final", "OLD.status = 'superseded'"),
    )


def _triggers(vendor):
    """(create, drop) statements for every trigger, for this database vendor."""
    statements = []
    for table in APPEND_ONLY:
        if vendor == "postgresql":
            statements.append((f"CREATE TRIGGER finance_{table}_append_only BEFORE UPDATE OR DELETE ON {table} "
                               "FOR EACH ROW EXECUTE FUNCTION finance_refuse_change();",
                               f"DROP TRIGGER finance_{table}_append_only ON {table};"))
            continue
        for operation in ("UPDATE", "DELETE"):
            name = f"finance_{table}_no_{operation.lower()}"
            statements.append((f"CREATE TRIGGER {name} BEFORE {operation} ON {table} "
                               "BEGIN SELECT RAISE(ABORT, 'finance record is append-only'); END",
                               f"DROP TRIGGER {name}"))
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
    for table, guard, condition in _guards(vendor):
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
        ('service', '0005_sandbox_payments'),
    ]

    operations = [
        migrations.CreateModel(
            name='InboxEvent',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('producer', models.CharField(max_length=40)),
                ('event_id', models.UUIDField()),
                ('type', models.CharField(max_length=100)),
                ('envelope_digest', models.CharField(max_length=64)),
                ('received_at', models.DateTimeField(default=django.utils.timezone.now)),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('producer', 'event_id'), name='fin_inbox_event_once')],
            },
        ),
        migrations.CreateModel(
            name='PointsSnapshot',
            fields=[
                ('snapshot_id', models.UUIDField(primary_key=True, serialize=False)),
                ('period_id', models.UUIDField()),
                ('rule_version', models.CharField(max_length=80)),
                ('snapshot_hash', models.CharField(max_length=64)),
                ('announced_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('inbox_event', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='points_snapshot', to='service.inboxevent')),
            ],
        ),
        migrations.CreateModel(
            name='AllocationRun',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('idempotency_key', models.CharField(max_length=128, unique=True)),
                ('policy_hash', models.CharField(max_length=64)),
                ('snapshot_hash', models.CharField(max_length=64)),
                ('currency', models.CharField(max_length=3)),
                ('revenue_total_minor', models.BigIntegerField()),
                ('creator_pool_minor', models.BigIntegerField()),
                ('platform_share_minor', models.BigIntegerField()),
                ('total_weight', models.BigIntegerField()),
                ('inputs_hash', models.CharField(max_length=64)),
                ('run_hash', models.CharField(max_length=64)),
                ('computed_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('snapshot', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='runs', to='service.pointssnapshot')),
            ],
        ),
        migrations.CreateModel(
            name='RevenueRecord',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('source_class', models.CharField(max_length=24)),
                ('producer', models.CharField(max_length=40)),
                ('provider_reference', models.CharField(max_length=128)),
                ('evidence_id', models.UUIDField()),
                ('evidence_hash', models.CharField(max_length=64)),
                ('currency', models.CharField(max_length=3)),
                ('amount_minor', models.BigIntegerField()),
                ('state', models.CharField(choices=[('recorded', 'Recorded'), ('recognized', 'Recognized'), ('collected', 'Collected'), ('reconciled', 'Reconciled')], default='recorded', max_length=10)),
                ('recorded_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('inbox_event', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='revenue_record', to='service.inboxevent')),
            ],
        ),
        migrations.CreateModel(
            name='AllocationRunRevenue',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('run', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='revenue', to='service.allocationrun')),
                ('revenue_record', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='allocation', to='service.revenuerecord')),
            ],
        ),
        migrations.CreateModel(
            name='SharingPolicyVersion',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('label', models.CharField(max_length=80, unique=True)),
                ('environment', models.CharField(default='sandbox_fixture', max_length=16)),
                ('parameters', models.JSONField()),
                ('content_hash', models.CharField(max_length=64)),
                ('status', models.CharField(choices=[('draft', 'Draft'), ('submitted', 'Submitted'), ('approved', 'Approved'), ('superseded', 'Superseded')], default='draft', max_length=10)),
                ('author_id', models.UUIDField()),
                ('approver_id', models.UUIDField(blank=True, null=True)),
                ('independent_evidence_ref', models.CharField(blank=True, default='', max_length=128)),
                ('effective_from', models.DateTimeField(blank=True, null=True)),
                ('effective_until', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(default=django.utils.timezone.now)),
                ('approved_at', models.DateTimeField(blank=True, null=True)),
            ],
            options={
                'constraints': [models.UniqueConstraint(condition=models.Q(('status', 'approved')), fields=('environment',), name='fin_sharing_policy_one_approved'), models.CheckConstraint(condition=models.Q(models.Q(('effective_until__gt', models.F('effective_from')), ('status', 'superseded')), models.Q(models.Q(('status', 'superseded'), _negated=True), ('effective_until__isnull', True)), _connector='OR'), name='fin_sharing_policy_window'), models.CheckConstraint(condition=models.Q(('environment', 'sandbox_fixture')), name='fin_sharing_policy_sandbox'), models.CheckConstraint(condition=models.Q(('status__in', ['draft', 'submitted', 'approved', 'superseded'])), name='fin_sharing_policy_status'), models.CheckConstraint(condition=models.Q(models.Q(('status__in', ['approved', 'superseded']), _negated=True), models.Q(('approved_at__isnull', False), ('approver_id__isnull', False), ('effective_from__isnull', False), models.Q(('independent_evidence_ref', ''), _negated=True), models.Q(('approver_id', models.F('author_id')), _negated=True)), _connector='OR'), name='fin_sharing_policy_approval')],
            },
        ),
        migrations.AddField(
            model_name='allocationrun',
            name='policy_version',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='runs', to='service.sharingpolicyversion'),
        ),
        migrations.CreateModel(
            name='AllocationLine',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('account_id', models.UUIDField()),
                ('weight', models.BigIntegerField()),
                ('floor_minor', models.BigIntegerField()),
                ('remainder', models.BigIntegerField()),
                ('rank', models.PositiveIntegerField()),
                ('adjustment_minor', models.PositiveSmallIntegerField()),
                ('amount_minor', models.BigIntegerField()),
                ('run', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='lines', to='service.allocationrun')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('run', 'account_id'), name='fin_allocation_line_once'), models.UniqueConstraint(fields=('run', 'rank'), name='fin_allocation_line_rank'), models.CheckConstraint(condition=models.Q(('adjustment_minor__lte', 1), ('amount_minor', django.db.models.expressions.CombinedExpression(models.F('floor_minor'), '+', models.F('adjustment_minor'))), ('floor_minor__gte', 0), ('remainder__gte', 0), ('weight__gt', 0)), name='fin_allocation_line_sum')],
            },
        ),
        migrations.CreateModel(
            name='PointsSnapshotLoad',
            fields=[
                ('snapshot', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, primary_key=True, related_name='load', serialize=False, to='service.pointssnapshot')),
                ('row_count', models.PositiveIntegerField()),
                ('total_points', models.BigIntegerField()),
                ('loaded_at', models.DateTimeField(default=django.utils.timezone.now)),
            ],
            options={
                'constraints': [models.CheckConstraint(condition=models.Q(('total_points__gte', 0)), name='fin_snapshot_total')],
            },
        ),
        migrations.CreateModel(
            name='PointsSnapshotRow',
            fields=[
                ('id', models.BigAutoField(primary_key=True, serialize=False)),
                ('account_id', models.UUIDField()),
                ('eligible_points', models.BigIntegerField()),
                ('snapshot', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='rows', to='service.pointssnapshot')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('snapshot', 'account_id'), name='fin_snapshot_row_once'), models.CheckConstraint(condition=models.Q(('eligible_points__gt', 0)), name='fin_snapshot_row_positive')],
            },
        ),
        migrations.AddConstraint(
            model_name='revenuerecord',
            constraint=models.UniqueConstraint(fields=('producer', 'provider_reference'), name='fin_revenue_reference_once'),
        ),
        migrations.AddConstraint(
            model_name='revenuerecord',
            constraint=models.CheckConstraint(condition=models.Q(('amount_minor__gt', 0)), name='fin_revenue_positive'),
        ),
        migrations.AddConstraint(
            model_name='revenuerecord',
            constraint=models.CheckConstraint(condition=models.Q(('source_class__in', ('network_advertising', 'direct_advertising', 'sponsorship', 'ticket_platform_fee', 'ticket_face_value', 'refund_or_chargeback', 'other'))), name='fin_revenue_class'),
        ),
        migrations.AddConstraint(
            model_name='revenuerecord',
            constraint=models.CheckConstraint(condition=models.Q(('state__in', ['recorded', 'recognized', 'collected', 'reconciled'])), name='fin_revenue_state'),
        ),
        migrations.AddConstraint(
            model_name='allocationrun',
            constraint=models.CheckConstraint(condition=models.Q(('creator_pool_minor__gte', 0), ('platform_share_minor__gte', 0), ('revenue_total_minor', django.db.models.expressions.CombinedExpression(models.F('creator_pool_minor'), '+', models.F('platform_share_minor'))), ('revenue_total_minor__gt', 0), ('total_weight__gt', 0)), name='fin_allocation_run_conserves'),
        ),
        migrations.RunPython(forwards, backwards),
    ]

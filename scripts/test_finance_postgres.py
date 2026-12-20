"""Finance ledger guards on a disposable, TLS-only PostgreSQL (#313, INV-01 and INV-02).

SQLite runs the Finance suite but cannot show the PostgreSQL triggers of migration 0003: the append-only refusal and
the deferred check, at commit, that every journal has at least two postings and balances per currency. This script
applies every Finance migration on PostgreSQL and proves those triggers refuse direct writes that bypass the ledger.

It reuses the foundations fixture, whose disposable administrator applies infra/postgres/schema_isolation.sql and
provisions the existing services. This script adds only disposable Finance logins, migrates as Finance's owner role,
then reapplies the isolation script so its concrete least-privilege grants can be read back. Tests run as Finance's
runtime login. Run as an unprivileged OS user with PostgreSQL tools on PATH, as in CI.
"""
import io
import json
import os
import secrets
import subprocess
import sys
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
SERVICE = "finance"
OTHER_SERVICES = ("gateway", "identity", "creators", "content", "engagement", "points",
                  "moderation", "audit", "business")
# Test data, not an approved policy (the same currencies as services/finance/tests/support.py).
TEST_POLICY = {"currencies": {"USD": 2, "LRD": 2}}
TRIGGERS = {("service_journal", "finance_journal_append_only"), ("service_posting", "finance_posting_append_only"),
            ("service_journal", "finance_journal_balanced"), ("service_posting", "finance_posting_balanced"),
            ("service_paymentprovidersubmission",
             "finance_service_paymentprovidersubmission_append_only"),
            ("service_paymentprovideroutcome", "finance_service_paymentprovideroutcome_append_only"),
            ("service_paymentwebhookreceipt", "finance_service_paymentwebhookreceipt_append_only"),
            ("service_paymentreconciliationdaylock",
             "finance_service_paymentreconciliationdaylock_append_only"),
            ("service_paymentreconciliationrun",
             "finance_service_paymentreconciliationrun_append_only"),
            ("service_paymentreconciliationrecord",
             "finance_service_paymentreconciliationrecord_append_only"),
            # P5-02 (#314): allocation runs (0006, kept through the 0012 ALTERs) and the O11 views basis (0012).
            ("service_allocationrun", "finance_service_allocationrun_append_only"),
            ("service_allocationline", "finance_service_allocationline_append_only"),
            ("service_allocationrunrevenue", "finance_service_allocationrunrevenue_append_only"),
            ("service_viewssnapshot", "finance_service_viewssnapshot_append_only"),
            ("service_viewssnapshotload", "finance_service_viewssnapshotload_append_only"),
            ("service_viewssnapshotrow", "finance_service_viewssnapshotrow_append_only"),
            # DEC-P2-30 P6 and P7 (#314): grant changes, grants and the two-person period close (0013).
            *{(table, f"finance_{table}_append_only") for table in (
                "service_financegrantchange", "service_financegrantdecision", "service_financegrant",
                "service_financegrantrevocation", "service_periodcloserequest", "service_periodcloseapproval",
                "service_financeauthorityaudit",
                # Issues 314 and 317: the staff API's stored answers and counted requests (0015).
                "service_financestaffidempotency", "service_financestaffattempt")}}


def tests():
    sys.path.insert(0, str(ROOT / "services" / SERVICE))
    os.environ["DJANGO_SETTINGS_MODULE"] = "service.settings"
    import django
    django.setup()
    from datetime import datetime, timedelta, timezone
    from django.db import DatabaseError, IntegrityError, close_old_connections, connection, transaction
    from django.db.migrations.executor import MigrationExecutor
    from psycopg import sql
    from test_postgres_foundations import migration_connection
    from service import ledger, payment_providers, payments, refunds
    from service.models import (Journal, Payment, Refund, RefundFact, RefundTicket, PaymentProviderOutcome, PaymentProviderSubmission,
                                PaymentReconciliationDayLock, PaymentReconciliationRecord,
                                PaymentReconciliationRun, PaymentWebhookReceipt, Posting)

    def triggers():
        with connection.cursor() as cursor:
            cursor.execute("SELECT c.relname, t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
                           "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s AND NOT t.tgisinternal",
                           [SERVICE])
            return set(cursor.fetchall())

    def admin_database():
        import psycopg
        fixture = Path(os.environ["KOLOVIBE_PG_FIXTURE"])
        return psycopg.connect(
            dbname=os.environ["KOLOVIBE_DB_NAME"], host=os.environ["KOLOVIBE_DB_HOST"],
            port=os.environ["KOLOVIBE_DB_PORT"], user="kolovibe_ci_admin",
            password=(fixture / "admin-password").read_text().strip(), sslmode="verify-full",
            sslrootcert=os.environ["KOLOVIBE_DB_SSLROOTCERT"], autocommit=True)

    class FinancePostgres(unittest.TestCase):
        @classmethod
        def setUpClass(cls):
            ledger.sync_currencies()
            cls.book = ledger.create_sandbox_book("pg-" + uuid.uuid4().hex[:16], "USD")
            cls.period = ledger.open_period(cls.book, "2026-12", datetime(2026, 12, 1, tzinfo=timezone.utc),
                                            datetime(2027, 1, 1, tzinfo=timezone.utc))
            cls.cash = ledger.open_account(cls.book, code="1100", name="Test cash", type="asset", currency="USD")
            cls.revenue = ledger.open_account(cls.book, code="4100", name="Test revenue", type="revenue", currency="USD")
            cls.lrd_cash = ledger.open_account(cls.book, code="1100", name="Test cash", type="asset", currency="LRD")

        def post(self, amount=500):
            return ledger.post(self.book, kind="revenue_recognized", template="T1", period=self.period,
                               idempotency_key="pg-journal-" + uuid.uuid4().hex,
                               postings=[(self.cash, "debit", amount), (self.revenue, "credit", amount)])

        def direct_journal(self, lines):
            """Write a journal and its postings straight to the tables, bypassing the ledger's own checks."""
            with transaction.atomic():
                journal = Journal.objects.create(
                    book=self.book, seq=10**12 + secrets.randbelow(10**12), kind="direct", template="T0",
                    period=self.period, idempotency_key="pg-direct-" + uuid.uuid4().hex, content_digest="0" * 64,
                    prev_hash="0" * 64, hash=secrets.token_hex(32))
                for account, side, amount in lines:
                    Posting.objects.create(journal=journal, account=account, side=side, amount_minor=amount,
                                           currency_id=account.currency_id)

        def assert_refused_at_commit(self, lines, message):
            journals = Journal.objects.count()
            with self.assertRaisesRegex(IntegrityError, message):
                self.direct_journal(lines)
            self.assertEqual(Journal.objects.count(), journals)

        def test_every_migration_is_applied_on_postgresql_in_the_finance_schema(self):
            self.assertEqual(connection.vendor, "postgresql")
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_schema()")
                self.assertEqual(cursor.fetchone()[0], SERVICE)
            migrator = migration_connection("migration_state")
            try:
                executor = MigrationExecutor(migrator)
                self.assertEqual(executor.migration_plan(executor.loader.graph.leaf_nodes("service")), [])
            finally:
                migrator.close()
            self.assertLessEqual(TRIGGERS, triggers())

        def test_a_views_basis_and_its_allocation_run_are_append_only_on_postgresql(self):
            # Everything is rolled back at the end, so the migration round trip below still starts from no run.
            class Rollback(Exception):
                pass

            try:
                with transaction.atomic():
                    from service.models import (AllocationRun, InboxEvent, SharingPolicyVersion, ViewsSnapshot,
                                                ViewsSnapshotRow)
                    inbox = InboxEvent.objects.create(producer="engagement", event_id=uuid.uuid4(), type="pg-test",
                                                      envelope_digest="0" * 64)
                    snapshot = ViewsSnapshot.objects.create(snapshot_id=uuid.uuid4(), period="2026-12",
                                                            rule_version="qualified_views_v1", snapshot_hash="a" * 64,
                                                            inbox_event=inbox)
                    ViewsSnapshotRow.objects.create(snapshot=snapshot, creator_account_id=uuid.uuid4(),
                                                    qualified_views=3)
                    version = SharingPolicyVersion.objects.create(label="pg-" + uuid.uuid4().hex, parameters={},
                                                                  content_hash="b" * 64, author_id=uuid.uuid4())
                    now = datetime.now(timezone.utc)
                    run = AllocationRun.objects.create(
                        idempotency_key="pg-run-" + uuid.uuid4().hex, policy_version=version, policy_hash="b" * 64,
                        period=self.period, basis_snapshot=snapshot, snapshot_hash="a" * 64, currency="USD",
                        hold_days=30, hold_until=now + timedelta(days=30), revenue_total_minor=10,
                        creator_pool_minor=5, platform_share_minor=5, total_weight=3, inputs_hash="c" * 64,
                        run_hash="d" * 64, computed_at=now)
                    attempts = (lambda: AllocationRun.objects.filter(pk=run.pk).update(hold_until=now),
                                lambda: AllocationRun.objects.filter(pk=run.pk).delete(),
                                lambda: ViewsSnapshot.objects.filter(pk=snapshot.pk).update(snapshot_hash="e" * 64),
                                lambda: ViewsSnapshotRow.objects.filter(snapshot=snapshot).update(qualified_views=9))
                    for attempt in attempts:
                        with self.assertRaises(DatabaseError), transaction.atomic():
                            attempt()
                    with self.assertRaises(IntegrityError), transaction.atomic():  # one run per period and currency
                        AllocationRun.objects.create(
                            idempotency_key="pg-run-" + uuid.uuid4().hex, policy_version=version, policy_hash="b" * 64,
                            period=self.period, basis_snapshot=snapshot, snapshot_hash="a" * 64, currency="USD",
                            hold_days=30, hold_until=now + timedelta(days=30), revenue_total_minor=10,
                            creator_pool_minor=5,
                            platform_share_minor=5, total_weight=3, inputs_hash="c" * 64, run_hash="d" * 64,
                            computed_at=now)
                    self.assertEqual(AllocationRun.objects.get(pk=run.pk).hold_days, 30)
                    raise Rollback
            except Rollback:
                pass

        def test_runtime_has_no_access_to_another_service_schema_or_money_table(self):
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_has_role(current_user, 'kolovibe_finance', 'USAGE')")
                self.assertFalse(cursor.fetchone()[0])
                cursor.execute("SELECT has_schema_privilege(current_user, 'finance', 'USAGE'), "
                               "has_schema_privilege(current_user, 'finance', 'CREATE')")
                self.assertEqual(cursor.fetchone(), (True, False))
                cursor.execute("SELECT has_database_privilege(current_user, current_database(), 'TEMPORARY')")
                self.assertFalse(cursor.fetchone()[0])
                with self.assertRaisesRegex(DatabaseError, "permission denied"):
                    with transaction.atomic():
                        cursor.execute("CREATE TEMP TABLE finance_temp_probe (id integer)")
            for other in OTHER_SERVICES:
                for operation, query, params in (
                    ("select", sql.SQL("SELECT * FROM {}.event_outbox").format(sql.Identifier(other)), []),
                    ("insert", sql.SQL("INSERT INTO {}.event_outbox "
                                       "(id,event_type,payload) VALUES (%s,'probe',%s::jsonb)")
                     .format(sql.Identifier(other)), [uuid.uuid4(), "{}"]),
                ):
                    with self.subTest(other=other, operation=operation):
                        with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
                            cursor.execute(query, params)

        def test_D_05_runtime_login_can_prove_no_migration_is_pending(self):
            from django.db.migrations.executor import MigrationExecutor

            executor = MigrationExecutor(connection)
            executor.loader.check_consistent_history(connection)
            self.assertEqual(executor.migration_plan(executor.loader.graph.leaf_nodes()), [])

        def test_runtime_grants_are_exact_for_the_current_finance_schema(self):
            update_columns = {
                "service_period": {"state", "closed_at"},
                "service_balanceprojection": {"balance_minor", "as_of_seq"},
                "service_payment": {"state", "version", "journal_id", "failure_code", "settled_at"},
                "service_paymentfact": {"published_at"},
                "service_refund": {"state", "version", "journal_id", "failure_class", "settled_at"},
                "service_refundticket": {"open"},
                "service_refundfact": {"published_at"},
                "service_revenuerecord": {"state"},
                "service_sharingpolicyversion": {
                    "status", "approver_id", "independent_evidence_ref", "effective_from", "effective_until",
                    "approved_at",
                },
            }
            with connection.cursor() as cursor:
                cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = %s", [SERVICE])
                tables = {row[0] for row in cursor.fetchall()}
                domain = {name for name in tables if name.startswith("service_")}
                self.assertTrue(domain)
                for table in domain:
                    with self.subTest(table=table):
                        cursor.execute("SELECT has_table_privilege(current_user, %s, 'SELECT'), "
                                       "has_table_privilege(current_user, %s, 'INSERT'), "
                                       "has_table_privilege(current_user, %s, 'DELETE'), "
                                       "has_table_privilege(current_user, %s, 'TRUNCATE'), "
                                       "has_table_privilege(current_user, %s, 'TRIGGER'), "
                                       "has_table_privilege(current_user, %s, 'REFERENCES')",
                                       [table] * 6)
                        self.assertEqual(cursor.fetchone(), (True, True, False, False, False, False))
                        cursor.execute("SELECT column_name FROM information_schema.columns "
                                       "WHERE table_schema = %s AND table_name = %s", [SERVICE, table])
                        columns = [row[0] for row in cursor.fetchall()]
                        expected = update_columns.get(table)
                        for column in columns:
                            cursor.execute("SELECT has_column_privilege(current_user, %s, %s, 'UPDATE')",
                                           [table, column])
                            allowed = table in update_columns and (
                                expected is None or column in expected)
                            self.assertEqual(cursor.fetchone()[0], allowed)
                cursor.execute("SELECT has_table_privilege(current_user, 'internal_request_nonce', 'SELECT'), "
                               "has_table_privilege(current_user, 'internal_request_nonce', 'INSERT'), "
                               "has_table_privilege(current_user, 'internal_request_nonce', 'DELETE'), "
                               "has_any_column_privilege(current_user, 'internal_request_nonce', 'UPDATE')")
                self.assertEqual(cursor.fetchone(), (True, True, True, False))
                for table, expected_updates in (
                    ("event_outbox", {"payload", "published_at", "attempts"}),
                    ("event_inbox", set()),
                ):
                    with self.subTest(table=table):
                        cursor.execute(
                            "SELECT has_table_privilege(current_user, %s, 'SELECT'), "
                            "has_table_privilege(current_user, %s, 'INSERT'), "
                            "has_table_privilege(current_user, %s, 'DELETE'), "
                            "has_table_privilege(current_user, %s, 'TRUNCATE'), "
                            "has_table_privilege(current_user, %s, 'TRIGGER'), "
                            "has_table_privilege(current_user, %s, 'REFERENCES')",
                            [table] * 6,
                        )
                        self.assertEqual(cursor.fetchone(), (True, True, False, False, False, False))
                        cursor.execute(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_schema = %s AND table_name = %s",
                            [SERVICE, table],
                        )
                        cursor.execute(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_schema = %s AND table_name = %s",
                            [SERVICE, table],
                        )
                        columns = [row[0] for row in cursor.fetchall()]
                        actual_updates = set()
                        for column in columns:
                            cursor.execute(
                                "SELECT has_column_privilege(current_user, %s, %s, 'UPDATE')",
                                [table, column],
                            )
                            if cursor.fetchone()[0]:
                                actual_updates.add(column)
                        self.assertEqual(actual_updates, expected_updates)
                # D-05: readiness reads the migration history (pending migrations keep Finance unready), so the
                # runtime may SELECT it, and only that: it can never write, rewrite or delete a history row.
                cursor.execute(
                    "SELECT has_table_privilege(current_user, 'django_migrations', 'SELECT'), "
                    "has_table_privilege(current_user, 'django_migrations', 'INSERT') "
                    "OR has_table_privilege(current_user, 'django_migrations', 'UPDATE') "
                    "OR has_table_privilege(current_user, 'django_migrations', 'DELETE') "
                    "OR has_table_privilege(current_user, 'django_migrations', 'TRUNCATE') "
                    "OR has_table_privilege(current_user, 'django_migrations', 'TRIGGER') "
                    "OR has_table_privilege(current_user, 'django_migrations', 'REFERENCES')"
                )
                self.assertEqual(cursor.fetchone(), (True, False))
                cursor.execute("SELECT c.relname, has_sequence_privilege(current_user, c.oid, 'USAGE'), "
                               "has_sequence_privilege(current_user, c.oid, 'SELECT'), "
                               "has_sequence_privilege(current_user, c.oid, 'UPDATE') "
                               "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                               "WHERE n.nspname = %s AND c.relkind = 'S'", [SERVICE])
                sequences = cursor.fetchall()
                self.assertTrue(sequences)
                self.assertTrue(all(usage and read and not update for _, usage, read, update in sequences))
                cursor.execute("SELECT p.oid, p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                               "WHERE n.nspname = %s", [SERVICE])
                functions = cursor.fetchall()
                self.assertTrue(functions)
                for oid, function in functions:
                    cursor.execute("SELECT has_function_privilege(current_user, %s, 'EXECUTE')", [oid])
                    self.assertFalse(cursor.fetchone()[0], function)

        def test_no_unapproved_direct_readback_role_exists(self):
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = 'kolovibe_finance_ro'")
                self.assertIsNone(cursor.fetchone())

        def test_a_balanced_journal_commits_through_the_ledger(self):
            journal = self.post()
            self.assertEqual(Posting.objects.filter(journal=journal).count(), 2)
            self.assertEqual(ledger.balance(self.cash) + ledger.balance(self.revenue), 0)

        def test_runtime_cannot_update_or_delete_journals_and_postings(self):
            journal = self.post(700)
            before = sorted(Posting.objects.filter(journal=journal).values_list("id", "side", "amount_minor"))
            for statement in ("UPDATE service_journal SET kind = 'rewritten' WHERE id = %s",
                              "DELETE FROM service_journal WHERE id = %s",
                              "UPDATE service_posting SET amount_minor = amount_minor + 1 WHERE journal_id = %s",
                              "DELETE FROM service_posting WHERE journal_id = %s"):
                with self.subTest(statement=statement):
                    with self.assertRaisesRegex(DatabaseError, "permission denied"), transaction.atomic(), \
                            connection.cursor() as cursor:
                        cursor.execute(statement, [journal.id])
            self.assertEqual(Journal.objects.get(pk=journal.pk).kind, "revenue_recognized")
            self.assertEqual(sorted(Posting.objects.filter(journal=journal).values_list("id", "side", "amount_minor")),
                             before)

        def test_temp_shadow_table_cannot_bypass_the_persistent_posting_guard(self):
            """Even if TEMP is accidentally granted, a runtime temp table cannot stand in for persistent postings."""
            journal_id = uuid.uuid4()
            login = os.environ["KOLOVIBE_DB_USER"]
            with admin_database() as admin:
                admin.execute("GRANT TEMPORARY ON DATABASE " + sql.Identifier(os.environ["KOLOVIBE_DB_NAME"])
                              .as_string(admin) + " TO " + sql.Identifier(login).as_string(admin))
            try:
                with connection.cursor() as cursor:
                    cursor.execute("CREATE TEMP TABLE service_posting "
                                   "(journal_id uuid, currency_id varchar(3), side varchar(6), amount_minor bigint)")
                with self.assertRaisesRegex(IntegrityError, "fewer than two postings"):
                    with transaction.atomic(), connection.cursor() as cursor:
                        Journal.objects.create(
                            id=journal_id, book=self.book, seq=10**12 + secrets.randbelow(10**12),
                            kind="temp-shadow", template="T0", period=self.period,
                            idempotency_key="pg-shadow-" + uuid.uuid4().hex, content_digest="0" * 64,
                            prev_hash="0" * 64, hash=secrets.token_hex(32))
                        cursor.execute("INSERT INTO pg_temp.service_posting "
                                       "(journal_id, currency_id, side, amount_minor) VALUES "
                                       "(%s, %s, 'debit', 100), (%s, %s, 'credit', 100)",
                                       [journal_id, self.cash.currency_id, journal_id, self.cash.currency_id])
                self.assertFalse(Journal.objects.filter(pk=journal_id).exists())
            finally:
                with connection.cursor() as cursor:
                    cursor.execute("DROP TABLE IF EXISTS pg_temp.service_posting")
                with admin_database() as admin:
                    admin.execute("REVOKE TEMPORARY ON DATABASE " + sql.Identifier(os.environ["KOLOVIBE_DB_NAME"])
                                  .as_string(admin) + " FROM " + sql.Identifier(login).as_string(admin))

        def test_migration_owner_is_still_stopped_by_the_append_only_triggers(self):
            journal = self.post(701)
            migrator = migration_connection("owner_guard")
            try:
                for statement in ("UPDATE service_journal SET kind = 'rewritten' WHERE id = %s",
                                  "DELETE FROM service_journal WHERE id = %s",
                                  "UPDATE service_posting SET amount_minor = amount_minor + 1 WHERE journal_id = %s",
                                  "DELETE FROM service_posting WHERE journal_id = %s"):
                    with self.subTest(statement=statement):
                        with self.assertRaisesRegex(DatabaseError, "append-only"), \
                                transaction.atomic(using=migrator.alias), migrator.cursor() as cursor:
                            cursor.execute(statement, [journal.id])
            finally:
                migrator.close()

        def test_an_unbalanced_journal_is_refused_at_commit(self):
            self.assert_refused_at_commit([(self.cash, "debit", 100), (self.revenue, "credit", 90)], "does not balance")

        def test_a_journal_must_balance_in_each_currency(self):
            self.assert_refused_at_commit([(self.lrd_cash, "debit", 100), (self.revenue, "credit", 100)],
                                          "does not balance")

        def test_a_single_posting_journal_is_refused_at_commit(self):
            self.assert_refused_at_commit([(self.cash, "debit", 100)], "fewer than two postings")

        def test_a_journal_without_postings_is_refused_at_commit(self):
            self.assert_refused_at_commit([], "fewer than two postings")

        def test_the_runtime_login_cannot_switch_the_guards_off_or_truncate(self):
            for table in ("service_journal", "service_posting"):
                for statement in ("ALTER TABLE {} DISABLE TRIGGER USER", "TRUNCATE {}"):
                    with self.subTest(table=table, statement=statement):
                        with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
                            cursor.execute(sql.SQL(statement).format(sql.Identifier(table)).as_string(cursor.cursor))
            with self.assertRaises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("SET ROLE kolovibe_finance")

        def test_provider_records_refuse_updates_and_deletes(self):
            reference = "sandbox:pg-" + uuid.uuid4().hex
            payment = Payment.objects.create(
                order_id=uuid.uuid4(), buyer_id=uuid.uuid4(), event_id=uuid.uuid4(),
                organizer_id=uuid.uuid4(), currency="USD", amount_minor=100,
                organizer_payable_minor=90, platform_fee_minor=10, fee_policy_id=uuid.uuid4(),
                pricing_snapshot_hash="a" * 64, expires_at=datetime.now(timezone.utc) + timedelta(hours=1))
            submission = PaymentProviderSubmission.objects.create(
                payment=payment, provider="sandbox", provider_reference=reference,
                idempotency_key="pg-payment-" + uuid.uuid4().hex, request_hash="b" * 64,
                submitted_at=datetime.now(timezone.utc))
            outcome = PaymentProviderOutcome.objects.create(
                payment=payment, provider="sandbox", event_id="pg-event-" + uuid.uuid4().hex,
                provider_reference=reference, state="failed", amount_minor=100, currency="USD",
                reason_code="sandbox_declined", outcome_hash="c" * 64,
                occurred_at=submission.submitted_at + timedelta(seconds=1))
            receipt = PaymentWebhookReceipt.objects.create(
                provider="sandbox", event_id=outcome.event_id, payload_hash="d" * 64,
                payment=payment, received_at=outcome.occurred_at)
            reconciliation = PaymentReconciliationRun.objects.create(
                provider="sandbox", reconciliation_date=outcome.occurred_at.date(),
                input_hash="e" * 64, completed_at=outcome.occurred_at + timedelta(hours=1))
            day_lock = PaymentReconciliationDayLock.objects.create(
                provider="sandbox", reconciliation_date=reconciliation.reconciliation_date)
            record = PaymentReconciliationRecord.objects.create(
                run=reconciliation, provider_reference=reference, payment=payment, state="exception",
                expected={}, observed={}, reason_codes=["fixture"])
            for model, row in (
                    (PaymentProviderSubmission, submission),
                    (PaymentProviderOutcome, outcome),
                    (PaymentWebhookReceipt, receipt),
                    (PaymentReconciliationRun, reconciliation),
                    (PaymentReconciliationDayLock, day_lock),
                    (PaymentReconciliationRecord, record)):
                if model is PaymentProviderSubmission:
                    statements = (
                        ("UPDATE service_paymentprovidersubmission SET id = id WHERE id = %s", "UPDATE"),
                        ("DELETE FROM service_paymentprovidersubmission WHERE id = %s", "DELETE"),
                    )
                elif model is PaymentProviderOutcome:
                    statements = (
                        ("UPDATE service_paymentprovideroutcome SET id = id WHERE id = %s", "UPDATE"),
                        ("DELETE FROM service_paymentprovideroutcome WHERE id = %s", "DELETE"),
                    )
                elif model is PaymentWebhookReceipt:
                    statements = (
                        ("UPDATE service_paymentwebhookreceipt SET id = id WHERE id = %s", "UPDATE"),
                        ("DELETE FROM service_paymentwebhookreceipt WHERE id = %s", "DELETE"),
                    )
                elif model is PaymentReconciliationRun:
                    statements = (
                        ("UPDATE service_paymentreconciliationrun SET id = id WHERE id = %s", "UPDATE"),
                        ("DELETE FROM service_paymentreconciliationrun WHERE id = %s", "DELETE"),
                    )
                elif model is PaymentReconciliationDayLock:
                    statements = (
                        ("UPDATE service_paymentreconciliationdaylock SET id = id WHERE id = %s", "UPDATE"),
                        ("DELETE FROM service_paymentreconciliationdaylock WHERE id = %s", "DELETE"),
                    )
                elif model is PaymentReconciliationRecord:
                    statements = (
                        ("UPDATE service_paymentreconciliationrecord SET id = id WHERE id = %s", "UPDATE"),
                        ("DELETE FROM service_paymentreconciliationrecord WHERE id = %s", "DELETE"),
                    )
                else:
                    raise AssertionError("unhandled provider record")
                migrator = migration_connection("provider_append_only")
                try:
                    for statement, operation in statements:
                        with self.subTest(model=model.__name__, statement=operation):
                            with self.assertRaisesRegex(DatabaseError, "append-only"), \
                                    transaction.atomic(using=migrator.alias), migrator.cursor() as cursor:
                                cursor.execute(statement, [row.id])
                finally:
                    migrator.close()

        def test_concurrent_different_reconciliation_statements_are_revisions_not_conflicts(self):
            adapter = payment_providers.sandbox_provider()
            day = (datetime.now(timezone.utc) - timedelta(days=2)).date()
            start = threading.Barrier(2)

            def statement(reference):
                return json.dumps({
                    "provider": "sandbox",
                    "reconciliation_date": day.isoformat(),
                    "entries": [{
                        "provider_reference": reference,
                        "state": "failed",
                        "amount_minor": 100,
                        "currency": "USD",
                        "occurred_at": datetime.combine(
                            day, datetime.min.time(), tzinfo=timezone.utc).isoformat(),
                        "reason_code": "sandbox_declined",
                    }],
                }, sort_keys=True, separators=(",", ":")).encode()

            def reconcile(reference):
                close_old_connections()
                try:
                    start.wait()
                    return payments.reconcile_daily(adapter, day, statement(reference)).id
                finally:
                    close_old_connections()

            references = ("sandbox:pg-concurrent-a-" + uuid.uuid4().hex,
                          "sandbox:pg-concurrent-b-" + uuid.uuid4().hex)
            with ThreadPoolExecutor(max_workers=2) as executor:
                ids = list(executor.map(reconcile, references))
            runs = list(PaymentReconciliationRun.objects.filter(
                provider="sandbox", reconciliation_date=day
            ).order_by("revision"))
            self.assertEqual((len(runs), {run.id for run in runs}, [run.revision for run in runs]),
                             (2, set(ids), [1, 2]))
            self.assertEqual(runs[1].supersedes_id, runs[0].id)

        # ---- issue 319 slice B: sandbox refunds ---------------------------------------------------------------------
        def refund_policy(self):
            from django.test import override_settings
            lines = lambda *spec: [{"account": a, "side": side, "amount": amount} for a, side, amount in spec]  # noqa
            return override_settings(FINANCE_POLICY={**TEST_POLICY, "refund_reason_codes": ["changed_plans"],
                                                     "business_event_templates": {
                payments.TEMPLATE: {"book": self.book.label, "kind": "ticket_payment", "template": "PG-T3",
                                    "lines": lines(("1100", "debit", "gross"), ("4100", "credit", "platform_fee"),
                                                   ("2200", "credit", "organizer_payable"))},
                refunds.TEMPLATE: {"book": self.book.label, "kind": "ticket_refund", "template": "PG-T4",
                                   "lines": lines(("2200", "debit", "organizer_payable"),
                                                  ("4100", "debit", "platform_fee"), ("1100", "credit", "refund_total"))},
            }})

        def refundable(self):
            """A succeeded 2 x 10.00 payment with a 1.00 buyer-borne fee, and its Events and snapshot answers."""
            if not ledger.Account.objects.filter(book=self.book, code="2200").exists():
                ledger.open_account(self.book, code="2200", name="Test payable", type="liability", currency="USD")
            order, ticket_type = uuid.uuid4(), str(uuid.uuid4())
            payment = Payment.objects.create(
                order_id=order, buyer_id=uuid.uuid4(), event_id=uuid.uuid4(), organizer_id=uuid.uuid4(),
                currency="USD", amount_minor=2100, organizer_payable_minor=2000, platform_fee_minor=100,
                fee_policy_id=uuid.uuid4(), pricing_snapshot_hash="f" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=1))
            payment = payments.settle(payment.id, "succeeded")
            snapshot = {"id": str(order), "order_id": str(order), "event_id": str(payment.event_id),
                        "organizer_id": str(payment.organizer_id), "payer_account_id": str(payment.buyer_id),
                        "reservation_id": str(uuid.uuid4()), "digest": "f" * 64, "captured_at": "2026-12-01T00:00:00Z",
                        "currency": "USD", "lines": [{"ticket_type_id": ticket_type, "quantity": 2,
                                                      "unit_price": {"amount": "10.00", "currency": "USD"}}],
                        "fee_policy_id": str(payment.fee_policy_id), "refund_policy_id": str(uuid.uuid4())}
            return payment, snapshot, ticket_type

        def peers(self, snapshot):
            """One patch for every thread (mock.patch itself is not thread-safe): Events answers by path."""
            from unittest.mock import patch

            class Answer(io.BytesIO):
                status = 200

            def answer(audience, path, **kwargs):
                body = snapshot if "order-pricing" in path else self.pg_events[path.rsplit("/", 1)[1]]
                return Answer(json.dumps(body).encode())
            self.pg_events = {}
            stack = __import__("contextlib").ExitStack()
            stack.enter_context(patch("service.refunds.internal_client.signed_internal_request", side_effect=answer))
            stack.enter_context(patch("service.payments.internal_client.signed_internal_request", side_effect=answer))
            return stack

        @__import__("contextlib").contextmanager
        def refund_setup(self):
            with self.refund_policy():
                payment, snapshot, ticket_type = self.refundable()
                with self.peers(snapshot):
                    yield payment, snapshot, ticket_type

        def ask(self, payment, snapshot, ticket_type, tickets):
            from django.test import RequestFactory
            refund_id = str(uuid.uuid4())
            self.pg_events[refund_id] = {
                "id": refund_id, "order_id": str(payment.order_id), "kind": "buyer_request", "state": "approved",
                "reason_code": "changed_plans",
                "tickets": [{"ticket_id": t, "ticket_type_id": ticket_type} for t in sorted(tickets)]}
            body = json.dumps({"order_id": str(payment.order_id), "payment_id": str(payment.id),
                               "refund_request_id": refund_id, "ticket_ids": tickets, "reason_code": "changed_plans",
                               "policy_id": snapshot["refund_policy_id"]}).encode()
            request = RequestFactory().post("/internal/finance/refund-requests", data=body,
                                            content_type="application/json")
            request.service_caller = "events"
            return refunds.create_request(request)

        def test_concurrent_refunds_of_one_ticket_create_exactly_one(self):
            with self.refund_setup() as (payment, snapshot, ticket_type):
                ticket = str(uuid.uuid4())
                start = threading.Barrier(4)

                def race(_):
                    close_old_connections()
                    try:
                        start.wait()
                        return self.ask(payment, snapshot, ticket_type, [ticket]).status_code
                    finally:
                        close_old_connections()
                with ThreadPoolExecutor(max_workers=4) as executor:
                    statuses = sorted(executor.map(race, range(4)))
            self.assertEqual(statuses, [202, 409, 409, 409])
            self.assertEqual(RefundTicket.objects.filter(ticket_id=ticket).count(), 1)

        def test_concurrent_refunds_never_exceed_the_tickets_bought(self):
            with self.refund_setup() as (payment, snapshot, ticket_type):
                start = threading.Barrier(3)

                def race(_):
                    close_old_connections()
                    try:
                        start.wait()
                        return self.ask(payment, snapshot, ticket_type, [str(uuid.uuid4())]).status_code
                    finally:
                        close_old_connections()
                with ThreadPoolExecutor(max_workers=3) as executor:
                    statuses = sorted(executor.map(race, range(3)))
            self.assertEqual(statuses, [202, 202, 409])  # two tickets of the type were bought
            self.assertEqual(sum(r.amount_minor for r in Refund.objects.filter(payment=payment)), 2000)

        def test_concurrent_settle_and_fail_apply_exactly_one_outcome(self):
            with self.refund_setup() as (payment, snapshot, ticket_type):
                response = self.ask(payment, snapshot, ticket_type, [str(uuid.uuid4())])
                self.assertEqual(response.status_code, 202)
                refund_id = json.loads(response.content)["id"]
                start = threading.Barrier(2)

                def race(outcome):
                    close_old_connections()
                    try:
                        start.wait()
                        return refunds.settle(refund_id, outcome).state
                    except ledger.LedgerError as error:
                        return error.code
                    finally:
                        close_old_connections()
                with ThreadPoolExecutor(max_workers=2) as executor:
                    results = list(executor.map(race, ("settled", "failed")))
            refund = Refund.objects.get(pk=refund_id)
            self.assertIn(refund.state, results)
            self.assertEqual(sorted(results), sorted([refund.state, "refund_settled"]))
            self.assertEqual(RefundFact.objects.filter(refund=refund).count(), 1)

        def test_refund_rows_refuse_changes_even_for_the_migration_owner(self):
            with self.refund_setup() as (payment, snapshot, ticket_type):
                response = self.ask(payment, snapshot, ticket_type, [str(uuid.uuid4())])
                refund = refunds.settle(json.loads(response.content)["id"], "settled")
            with self.assertRaises(DatabaseError), transaction.atomic():
                Refund.objects.filter(pk=refund.pk).update(amount_minor=1)  # runtime: no column privilege
            with self.assertRaises(DatabaseError), transaction.atomic():
                Refund.objects.filter(pk=refund.pk).update(state="failed")  # runtime: terminal refunds never change
            migrator = migration_connection("refund_guards")
            try:
                for statement in ("UPDATE service_refund SET amount_minor = 1 WHERE id = %s",
                                  "UPDATE service_refund SET state = 'failed' WHERE id = %s",
                                  "DELETE FROM service_refund WHERE id = %s",
                                  "DELETE FROM service_refundticket WHERE refund_id = %s",
                                  "UPDATE service_refundfact SET data = '{}' WHERE refund_id = %s"):
                    with self.subTest(statement=statement), self.assertRaisesRegex(DatabaseError, "append-only"), \
                            transaction.atomic(using=migrator.alias), migrator.cursor() as cursor:
                        cursor.execute(statement, [refund.id])
            finally:
                migrator.close()

    class FinanceMigrations(unittest.TestCase):
        """0003 reverses and reapplies on PostgreSQL over committed journals, as the migration login (disposable only)."""

        def test_the_triggers_reverse_and_reapply_and_journals_survive(self):
            migrator = migration_connection()
            executor = MigrationExecutor(migrator)
            head = executor.loader.graph.leaf_nodes("service")
            journals = Journal.objects.count()
            self.assertGreater(journals, 0)
            with migrator.cursor() as cursor:
                cursor.execute("SELECT has_schema_privilege(current_user, 'finance', 'CREATE')")
                self.assertTrue(cursor.fetchone()[0])
                for other in OTHER_SERVICES:
                    cursor.execute("SELECT has_schema_privilege(current_user, %s, 'USAGE') "
                                   "OR has_schema_privilege(current_user, %s, 'CREATE')", [other, other])
                    self.assertFalse(cursor.fetchone()[0], other)
            try:
                executor.migrate([("service", "0002_internal_nonce")])
                self.assertEqual(triggers() & TRIGGERS, set())
            finally:
                MigrationExecutor(migrator).migrate(head)
                migrator.close()
            self.assertLessEqual(TRIGGERS, triggers())
            self.assertEqual(Journal.objects.count(), journals)

    loader = unittest.defaultTestLoader
    # The migration round trip runs last: it removes the guards for a moment, so no other test may be mid-flight.
    suite = unittest.TestSuite([loader.loadTestsFromTestCase(FinancePostgres),
                                loader.loadTestsFromTestCase(FinanceMigrations)])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    connection.close()
    sys.exit(0 if result.wasSuccessful() else 1)


def provision(base, environments):
    """Give Finance disposable logins, run its migrations as owner, and read back final concrete grants."""
    import psycopg
    from psycopg import sql
    template = environments["business"]
    isolation = (ROOT / "infra/postgres/schema_isolation.sql").read_text()
    admin = dict(host="127.0.0.1", port=int(template["KOLOVIBE_DB_PORT"]), user="kolovibe_ci_admin",
                 password=(base / "admin-password").read_text(), sslmode="verify-full",
                 sslrootcert=template["KOLOVIBE_DB_SSLROOTCERT"])
    credentials = {}
    with psycopg.connect(dbname="kolovibe_ci", autocommit=True, **admin) as db:
        db.execute(isolation)
        for login, role in (("ci_" + SERVICE, f"kolovibe_{SERVICE}_rt"), (f"ci_{SERVICE}_mig", "kolovibe_" + SERVICE)):
            credentials[login] = base / f"{login}-password"
            credentials[login].touch(mode=0o600)
            credentials[login].write_text(secrets.token_urlsafe(48))
            exists = db.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", [login]).fetchone()
            if exists:
                db.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(login), sql.Literal(credentials[login].read_text())))
            else:
                db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(login), sql.Literal(credentials[login].read_text())))
            db.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(role), sql.Identifier(login)))
    policy = base / "finance-test-policy.json"
    policy.write_text(json.dumps(TEST_POLICY))
    runtime = dict(template, KOLOVIBE_DB_USER="ci_" + SERVICE, KOLOVIBE_DB_PASSWORD_FILE=str(credentials["ci_" + SERVICE]),
                   KOLOVIBE_PG_MIGRATION_USER=f"ci_{SERVICE}_mig",
                   KOLOVIBE_PG_MIGRATION_PASSWORD_FILE=str(credentials[f"ci_{SERVICE}_mig"]),
                   KOLOVIBE_SERVICE_NAME=SERVICE, KOLOVIBE_FINANCE_POLICY_FILE=str(policy))
    subprocess.run([sys.executable, "manage.py", "migrate", "--noinput"], cwd=ROOT / "services" / SERVICE, check=True,
                   env=dict(runtime, KOLOVIBE_DB_USER=f"ci_{SERVICE}_mig",
                            KOLOVIBE_DB_PASSWORD_FILE=str(credentials[f"ci_{SERVICE}_mig"]),
                            KOLOVIBE_DB_MIGRATION_ROLE="kolovibe_" + SERVICE))
    with psycopg.connect(dbname="kolovibe_ci", autocommit=True, **admin) as db:
        db.execute(isolation)
    return runtime


def main():
    from test_postgres_foundations import postgres_fixture
    with postgres_fixture() as (base, environments):
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--run"], check=True,
                       env=provision(base, environments))


if __name__ == "__main__":
    tests() if "--run" in sys.argv else main()

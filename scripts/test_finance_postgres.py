"""Finance ledger guards on a disposable, TLS-only PostgreSQL (#313, INV-01 and INV-02).

SQLite runs the Finance suite but cannot show the PostgreSQL triggers of migration 0003: the append-only refusal and
the deferred check, at commit, that every journal has at least two postings and balances per currency. This script
applies every Finance migration on PostgreSQL and proves those triggers refuse direct writes that bypass the ledger.

It reuses the foundations fixture. Finance is not yet in infra/postgres/schema_isolation.sql (it is not deployed), so
the fixture's admin runs that same file with its service list narrowed to Finance, giving Finance the same owner,
runtime and login model as every other service (D11-002). Migrations run as the migration login; tests run as the
runtime login. Run as an unprivileged OS user with PostgreSQL tools on PATH, as in CI.
"""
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
             "finance_service_paymentreconciliationrecord_append_only")}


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
    from service import ledger, payment_providers, payments
    from service.models import (Journal, Payment, PaymentProviderOutcome, PaymentProviderSubmission,
                                PaymentReconciliationDayLock, PaymentReconciliationRecord,
                                PaymentReconciliationRun, PaymentWebhookReceipt, Posting)

    def triggers():
        with connection.cursor() as cursor:
            cursor.execute("SELECT c.relname, t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid "
                           "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s AND NOT t.tgisinternal",
                           [SERVICE])
            return set(cursor.fetchall())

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
            executor = MigrationExecutor(connection)
            self.assertEqual(executor.migration_plan(executor.loader.graph.leaf_nodes("service")), [])
            self.assertLessEqual(TRIGGERS, triggers())

        def test_a_balanced_journal_commits_through_the_ledger(self):
            journal = self.post()
            self.assertEqual(Posting.objects.filter(journal=journal).count(), 2)
            self.assertEqual(ledger.balance(self.cash) + ledger.balance(self.revenue), 0)

        def test_update_and_delete_of_journals_and_postings_are_refused(self):
            journal = self.post(700)
            before = sorted(Posting.objects.filter(journal=journal).values_list("id", "side", "amount_minor"))
            for statement in ("UPDATE service_journal SET kind = 'rewritten' WHERE id = %s",
                              "DELETE FROM service_journal WHERE id = %s",
                              "UPDATE service_posting SET amount_minor = amount_minor + 1 WHERE journal_id = %s",
                              "DELETE FROM service_posting WHERE journal_id = %s"):
                with self.subTest(statement=statement):
                    with self.assertRaisesRegex(IntegrityError, "append-only"), transaction.atomic(), \
                            connection.cursor() as cursor:
                        cursor.execute(statement, [journal.id])
            self.assertEqual(Journal.objects.get(pk=journal.pk).kind, "revenue_recognized")
            self.assertEqual(sorted(Posting.objects.filter(journal=journal).values_list("id", "side", "amount_minor")),
                             before)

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
                for statement, operation in statements:
                    with self.subTest(model=model.__name__, statement=operation):
                        with self.assertRaisesRegex(IntegrityError, "append-only"), transaction.atomic(), \
                                connection.cursor() as cursor:
                            cursor.execute(statement, [row.id])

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

    class FinanceMigrations(unittest.TestCase):
        """0003 reverses and reapplies on PostgreSQL over committed journals, as the migration login (disposable only)."""

        def test_the_triggers_reverse_and_reapply_and_journals_survive(self):
            migrator = migration_connection()
            executor = MigrationExecutor(migrator)
            head = executor.loader.graph.leaf_nodes("service")
            journals = Journal.objects.count()
            self.assertGreater(journals, 0)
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
    """Give Finance its schema, owner and runtime roles, and two logins, exactly as the fixture does for the others."""
    import psycopg
    from psycopg import sql
    template = environments["business"]
    isolation = (ROOT / "infra/postgres/schema_isolation.sql").read_text()
    services = "ARRAY['gateway','identity','creators','content','engagement','points','moderation','audit','business']"
    if isolation.count(services) != 1:
        raise RuntimeError("schema_isolation.sql service list changed; update this fixture")
    admin = dict(host="127.0.0.1", port=int(template["KOLOVIBE_DB_PORT"]), user="kolovibe_ci_admin",
                 password=(base / "admin-password").read_text(), sslmode="verify-full",
                 sslrootcert=template["KOLOVIBE_DB_SSLROOTCERT"])
    credentials = {}
    with psycopg.connect(dbname="kolovibe_ci", autocommit=True, **admin) as db:
        db.execute(isolation.replace(services, f"ARRAY['{SERVICE}']"))
        for login, role in (("ci_" + SERVICE, f"kolovibe_{SERVICE}_rt"), (f"ci_{SERVICE}_mig", "kolovibe_" + SERVICE)):
            credentials[login] = base / f"{login}-password"
            credentials[login].touch(mode=0o600)
            credentials[login].write_text(secrets.token_urlsafe(48))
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
    return runtime


def main():
    from test_postgres_foundations import postgres_fixture
    with postgres_fixture() as (base, environments):
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--run"], check=True,
                       env=provision(base, environments))


if __name__ == "__main__":
    tests() if "--run" in sys.argv else main()

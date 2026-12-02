"""The verifier recomputes the ledger and finds tampering a direct database write could cause (INV-03, INV-21)."""
from io import StringIO

from django.core.management import CommandError, call_command
from django.db import connection

from service import ledger
from service.verify import verify_book

from .support import LedgerTestCase, key


class VerifierTests(LedgerTestCase):
    def setUp(self):
        super().setUp()
        self.first = self.recognise(1000)
        self.second = self.recognise(2000)
        ledger.reverse(self.first, period=self.period, idempotency_key=key())

    def test_a_clean_ledger_verifies(self):
        self.assertEqual(verify_book(self.book), [])
        out = StringIO()
        call_command("verify_ledger", stdout=out)
        self.assertIn("Ledger verified: 1 books", out.getvalue())

    def tamper(self, sql, *params):
        """Bypass the append-only triggers, as an attacker with table-owner rights could, then restore them."""
        with connection.cursor() as cursor:
            for table in ("service_journal", "service_posting"):
                for operation in ("update", "delete"):
                    cursor.execute(f"DROP TRIGGER finance_{table}_no_{operation}")
            cursor.execute(sql, params)
            for table in ("service_journal", "service_posting"):
                for operation in ("UPDATE", "DELETE"):
                    cursor.execute(f"CREATE TRIGGER finance_{table}_no_{operation.lower()} BEFORE {operation} ON "
                                   f"{table} BEGIN SELECT RAISE(ABORT, 'finance ledger is append-only'); END")

    def test_tampering_is_detected(self):
        if connection.vendor != "sqlite":
            self.skipTest("trigger bypass helper is written for SQLite")
        cases = {
            "content_altered": ("UPDATE service_posting SET amount_minor = amount_minor + 1 "
                                "WHERE journal_id = %s AND side = 'debit'", self.second.id.hex),
            "chain_broken": ("UPDATE service_journal SET prev_hash = %s WHERE id = %s", "f" * 64, self.second.id.hex),
            "sequence_gap": ("DELETE FROM service_posting WHERE journal_id = %s", self.second.id.hex),
        }
        for expected, (sql, *params) in cases.items():
            with self.subTest(case=expected):
                sid = connection.savepoint()
                self.tamper(sql, *params)
                codes = {code for code, _ in verify_book(self.book)}
                self.assertIn(expected if expected != "sequence_gap" else "journal_unbalanced", codes)
                connection.savepoint_rollback(sid)
        self.assertEqual(verify_book(self.book), [])

    def test_a_wrong_projection_fails_the_command(self):
        self.receivable.projection.__class__.objects.filter(pk=self.receivable.pk).update(balance_minor=1)
        self.assertIn(("projection_mismatch", str(self.receivable.id)), verify_book(self.book))
        with self.assertRaises(CommandError):
            call_command("verify_ledger", stdout=StringIO(), stderr=StringIO())

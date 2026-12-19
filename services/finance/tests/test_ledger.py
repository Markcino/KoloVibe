"""Ledger core invariants: INV-01, 02, 04, 07, 08, 09 and AC-FN-001/002."""
import random
from datetime import datetime, timezone

from django.db import IntegrityError, connection, transaction
from django.test import override_settings

from service import ledger
from service.ledger import LedgerError
from service.models import Book, Journal, Posting

from .support import POLICY, LedgerTestCase, close_period, close_period_approval, key


class PostingTests(LedgerTestCase):
    def test_a_balanced_journal_is_written_once_and_chained(self):
        first = self.recognise(1500)
        second = self.recognise(250)
        self.assertEqual((first.seq, second.seq), (1, 2))
        self.assertEqual((first.prev_hash, second.prev_hash), (ledger.GENESIS, first.hash))
        self.assertEqual((ledger.balance(self.receivable), ledger.balance(self.revenue)), (1750, -1750))
        self.assertEqual(self.receivable.projection.__class__.objects.get(pk=self.receivable.pk).balance_minor, 1750)

    def test_unbalanced_mixed_currency_and_malformed_journals_are_refused(self):
        cases = {
            "journal_unbalanced": [(self.receivable, "debit", 100), (self.revenue, "credit", 99)],
            "posting_amount": [(self.receivable, "debit", 0), (self.revenue, "credit", 0)],
            "posting_side": [(self.receivable, "dr", 100), (self.revenue, "credit", 100)],
            "posting_count": [(self.receivable, "debit", 100)],
        }
        cases["journal_unbalanced_currency"] = [(self.receivable, "debit", 100), (self.lrd_revenue, "credit", 100)]
        for name, postings in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(LedgerError) as raised:
                    ledger.post(self.book, kind="test", template="T0", period=self.period, idempotency_key=key(),
                                postings=postings)
                self.assertEqual(raised.exception.code, name.replace("_currency", ""))
        for amount in (1.5, "100", True, -5, 2**63):
            with self.subTest(amount=amount), self.assertRaises(LedgerError):
                ledger.post(self.book, kind="test", template="T0", period=self.period, idempotency_key=key(),
                            postings=[(self.receivable, "debit", amount), (self.revenue, "credit", amount)])
        self.assertFalse(Journal.objects.exists())

    def test_two_currencies_may_share_a_journal_only_if_each_balances(self):
        journal = ledger.post(self.book, kind="test", template="T0", period=self.period, idempotency_key=key(),
                              postings=[(self.receivable, "debit", 100), (self.revenue, "credit", 100),
                                        (self.lrd_bank, "debit", 7), (self.lrd_revenue, "credit", 7)])
        self.assertEqual({p.currency_id for p in journal.postings.all()}, {"USD", "LRD"})

    def test_accounts_of_another_book_are_refused(self):
        other = ledger.create_sandbox_book("sandbox-other", "USD")
        foreign = self.account("1200", "asset", book=other)
        with self.assertRaises(LedgerError) as raised:
            ledger.post(self.book, kind="test", template="T0", period=self.period, idempotency_key=key(),
                        postings=[(foreign, "debit", 5), (self.revenue, "credit", 5)])
        self.assertEqual(raised.exception.code, "account_not_in_book")

    def test_an_idempotency_key_takes_effect_once(self):
        first = self.recognise(900, idempotency_key="inbox-event-000000000001")
        self.assertEqual(self.recognise(900, idempotency_key="inbox-event-000000000001").id, first.id)
        with self.assertRaises(LedgerError) as raised:
            self.recognise(901, idempotency_key="inbox-event-000000000001")
        self.assertEqual(raised.exception.code, "idempotency_conflict")
        self.assertEqual((Journal.objects.count(), ledger.balance(self.receivable)), (1, 900))

    def test_closed_periods_accept_nothing_and_never_reopen(self):
        with self.assertRaises(LedgerError) as raised:  # DEC-P2-30 P7: only the two-person close moves a period
            ledger.advance_period(self.period)
        self.assertEqual(raised.exception.code, "period_close_unapproved")
        self.period = close_period(self.period, approve=False)
        self.recognise(10)  # closing still accepts closing entries
        with self.assertRaises(LedgerError) as raised:
            ledger.advance_period(self.period)
        self.assertEqual(raised.exception.code, "period_close_unapproved")
        self.period = close_period_approval(self.period)
        with self.assertRaises(LedgerError) as raised:
            self.recognise(10)
        self.assertEqual(raised.exception.code, "period_closed")
        self.assertRaises(LedgerError, ledger.advance_period, self.period)
        with self.assertRaises(LedgerError):
            ledger.open_period(self.book, "overlap", datetime(2026, 12, 15, tzinfo=timezone.utc),
                               datetime(2027, 1, 15, tzinfo=timezone.utc))

    def test_a_reversal_is_the_exact_contra_and_happens_once(self):
        original = self.recognise(1234)
        reversal = ledger.reverse(original, period=self.period, idempotency_key=key())
        self.assertEqual(reversal.reverses_id, original.id)
        self.assertEqual((ledger.balance(self.receivable), ledger.balance(self.revenue)), (0, 0))
        with self.assertRaises(LedgerError) as raised:
            ledger.reverse(original, period=self.period, idempotency_key=key())
        self.assertEqual(raised.exception.code, "already_reversed")
        with self.assertRaises(LedgerError) as raised:
            ledger.reverse(reversal, period=self.period, idempotency_key=key())
        self.assertEqual(raised.exception.code, "reversal_target")

    def test_random_balanced_journals_keep_every_invariant(self):
        rng = random.Random(20261202)
        accounts = [self.receivable, self.revenue, self.account("2100", "liability"), self.account("5100", "expense")]
        for _ in range(60):
            amounts = [rng.randint(1, 10**12) for _ in range(rng.randint(1, 4))]
            debits = [(rng.choice(accounts), "debit", amount) for amount in amounts]
            credit = (rng.choice(accounts), "credit", sum(amounts))
            ledger.post(self.book, kind="test", template="T0", period=self.period, idempotency_key=key(),
                        postings=debits + [credit])
        self.assertEqual(sum(ledger.balance(account) for account in accounts), 0)
        from service.verify import verify_book
        self.assertEqual(verify_book(self.book), [])


class GuardTests(LedgerTestCase):
    def test_no_live_book_can_exist(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Book.objects.create(label="live", environment="live", base_currency_id="USD")

    def test_only_policy_currencies_are_usable(self):
        with self.assertRaises(LedgerError) as raised:
            self.account("1100", "asset", currency="EUR")
        self.assertEqual(raised.exception.code, "currency_not_approved")
        with override_settings(FINANCE_POLICY={}), self.assertRaises(ledger.policy.PolicyUnavailable):
            self.account("1100", "asset", currency="USD")
        with override_settings(FINANCE_POLICY={"currencies": {"USD": 3, "LRD": 2}}), self.assertRaises(LedgerError):
            ledger.sync_currencies()
        for bad in ({"currencies": {"usd": 2}}, {"currencies": {"USD": 2.0}}, {"currencies": {"USD": 9}},
                    {"currencies": []}):
            with override_settings(FINANCE_POLICY=bad), self.assertRaises(ledger.policy.PolicyUnavailable):
                ledger.sync_currencies()

    def test_the_database_refuses_updates_and_deletes(self):
        journal = self.recognise(500)
        for sql in ("UPDATE service_journal SET kind = 'edited'", "DELETE FROM service_journal",
                    "UPDATE service_posting SET amount_minor = 1", "DELETE FROM service_posting"):
            with self.subTest(sql=sql), self.assertRaises(Exception), transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(sql)
        with self.assertRaises(Exception), transaction.atomic():
            Posting.objects.filter(journal=journal).update(amount_minor=1)
        self.assertEqual(ledger.balance(self.receivable), 500)


@override_settings(FINANCE_POLICY=POLICY)
class ScanTests(LedgerTestCase):
    def test_no_float_and_no_points_reference_in_finance_code(self):
        """INV-05 and INV-19: the service code (not its prose) never names float, and never names Points outside the
        allocation basis.

        Decision J (ADR-FIN-001; FIN accounting design 1.8) supersedes the original INV-19 wording: Finance holds a
        finalized eligible-Points snapshot, received as a signed event, as relative allocation weights only. Only
        the modules listed in `weight_modules` (paths relative to service/, so a same-named file in a subpackage is
        not exempt) may name it; `privacy.py` only reads the Finance-owned snapshot copy for owner export/retention and
        never allocates or posts it. The ledger, posting, payment, fee, money and policy code may not name it, and no
        module imports Points code (the inbox reads only the signed event; see also test_allocation).

        The service-identity modules are verbatim shared copies with timing floats and no money path; their drift
        test keeps them identical, so they are excluded here by name.
        """
        weight_modules = ("models.py", "inbox.py", "snapshots.py", "allocation.py", "privacy.py")
        import ast
        import pathlib
        root = pathlib.Path(__file__).resolve().parents[1] / "service"
        for path in root.rglob("*.py"):
            if path.relative_to(root).as_posix() in ("service_auth.py", "internal_client.py"):
                continue
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Name):
                    names.append(node.id)
                elif isinstance(node, ast.Attribute):
                    names.append(node.attr)
                elif isinstance(node, (ast.Import, ast.ImportFrom)):
                    names += [alias.name for alias in node.names] + [getattr(node, "module", None) or ""]
                with self.subTest(file=path.name, line=getattr(node, "lineno", 0)):
                    self.assertFalse(isinstance(node, ast.Constant) and isinstance(node.value, float), path)
                    for name in names:
                        self.assertNotIn(name, ("float", "FloatField"), path)
                        if path.relative_to(root).as_posix() not in weight_modules:
                            self.assertNotIn("points", name.lower(), path)
                    if isinstance(node, ast.ImportFrom):  # Finance's own models may be imported; Points code never
                        self.assertNotIn("points", (node.module or "").lower(), path)
                    elif isinstance(node, ast.Import):
                        self.assertFalse(any("points" in alias.name.lower() for alias in node.names), path)

"""Issue #315: provider-neutral sandbox submission, signed outcomes and daily reconciliation."""
import hashlib
import hmac
import io
import json
import secrets
import uuid
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.db import IntegrityError
from django.test import override_settings
from django.utils import timezone

from service import ledger, payment_providers, payments, policy
from service.models import (Journal, PaymentFact, PaymentProviderOutcome, PaymentProviderSubmission,
                            PaymentReconciliationRecord,
                            PaymentReconciliationRun, PaymentWebhookReceipt)

from .test_payments import PAYMENT_POLICY, PaymentTestCase


class SignedTestAdapter(payment_providers.SandboxPaymentProvider):
    """Test-only HMAC adapter with an ephemeral key; no webhook key enters production configuration."""

    def __init__(self):
        self.key = secrets.token_bytes(32)
        self.remote = {}

    @staticmethod
    def body(outcome):
        return json.dumps({
            "event_id": outcome.event_id,
            "provider_reference": outcome.provider_reference,
            "state": outcome.state,
            "amount_minor": outcome.amount_minor,
            "currency": outcome.currency,
            "occurred_at": outcome.occurred_at.isoformat(),
            "reason_code": outcome.reason_code,
        }, sort_keys=True, separators=(",", ":")).encode()

    def signature(self, raw):
        return hmac.new(self.key, raw, hashlib.sha256).hexdigest()

    def verify_webhook(self, raw_body, headers, *, now):
        expected = self.signature(raw_body)
        if not hmac.compare_digest(headers.get("x-test-signature", ""), expected):
            raise policy.PolicyUnavailable("provider_signature")
        data = json.loads(raw_body)
        return payment_providers.ProviderOutcome(
            event_id=data["event_id"], provider_reference=data["provider_reference"], state=data["state"],
            amount_minor=data["amount_minor"], currency=data["currency"],
            occurred_at=datetime.fromisoformat(data["occurred_at"]), reason_code=data["reason_code"])

    def retrieve(self, provider_reference):
        return self.remote[provider_reference]


class ProviderContractTests(PaymentTestCase):
    def adapter_outcome(self, payment, *, state="succeeded", **changes):
        values = {
            "event_id": f"event:{payment.id}:{state}",
            "provider_reference": f"sandbox:{payment.id}",
            "state": state,
            "amount_minor": payment.amount_minor,
            "currency": payment.currency,
            "occurred_at": timezone.now(),
            "reason_code": "" if state == "succeeded" else "sandbox_declined",
        }
        values.update(changes)
        return payment_providers.ProviderOutcome(**values)

    def submit(self, payment, adapter=None, *, now=None):
        return payments.submit(payment.id, adapter or payment_providers.sandbox_provider(), now=now)

    def another_payment(self):
        self.order = uuid.uuid4()
        self.snapshot["id"] = str(self.order)
        self.snapshot["order_id"] = str(self.order)
        return self.created()

    def statement(self, reconciliation_day, entries):
        return json.dumps({
            "provider": "sandbox",
            "reconciliation_date": reconciliation_day.isoformat(),
            "entries": [entry.value() for entry in entries],
        }, sort_keys=True, separators=(",", ":")).encode()

    def test_submission_is_explicit_deterministic_and_once(self):
        payment = self.created()
        adapter = payment_providers.sandbox_provider()
        submitted = self.submit(payment, adapter)
        repeated = self.submit(payment, adapter, now=timezone.now() + timedelta(minutes=1))
        self.assertEqual(
            (repeated.id, repeated.provider, repeated.provider_reference, repeated.idempotency_key,
             repeated.request_hash),
            (submitted.id, "sandbox", f"sandbox:{payment.id}", f"payment:{payment.id}",
             submitted.request_hash),
        )
        self.assertEqual(PaymentProviderSubmission.objects.count(), 1)
        self.assertEqual((payment.state, Journal.objects.count()), ("created", 0))

    def test_duplicate_outcome_is_idempotent_and_a_contradiction_is_refused(self):
        payment = self.created()
        adapter = payment_providers.sandbox_provider()
        self.submit(payment, adapter)
        outcome = self.adapter_outcome(payment)
        settled = payments.record_provider_outcome(payment.id, adapter, outcome)
        self.assertEqual(payments.record_provider_outcome(payment.id, adapter, outcome).id, settled.id)
        contradictory = self.adapter_outcome(payment, state="failed")
        with self.assertRaises(ledger.LedgerError) as raised:
            payments.record_provider_outcome(payment.id, adapter, contradictory)
        self.assertEqual(raised.exception.code, "payment_settled")
        self.assertEqual((PaymentProviderOutcome.objects.count(), Journal.objects.count(),
                          PaymentFact.objects.count()), (1, 1, 1))

    def test_amount_currency_and_reference_must_match_before_any_state_change(self):
        payment = self.created()
        adapter = payment_providers.sandbox_provider()
        self.submit(payment, adapter)
        cases = (
            ({"amount_minor": payment.amount_minor + 1}, "provider_amount_mismatch"),
            ({"currency": "LRD"}, "provider_currency_mismatch"),
            ({"provider_reference": f"sandbox:{uuid.uuid4()}"}, "provider_reference_mismatch"),
        )
        for changes, code in cases:
            with self.subTest(changes=changes), self.assertRaises(ledger.LedgerError) as raised:
                payments.record_provider_outcome(payment.id, adapter, self.adapter_outcome(payment, **changes))
            self.assertEqual(raised.exception.code, code)
            payment.refresh_from_db()
            self.assertEqual((payment.state, payment.version, payment.journal_id), ("created", 1, None))
        self.assertEqual((PaymentProviderOutcome.objects.count(), Journal.objects.count(),
                          PaymentFact.objects.count()), (0, 0, 0))

    def test_live_provider_selection_and_sandbox_webhooks_are_unavailable(self):
        for name in ("card-live", "wallet-live", "provider-not-selected"):
            with self.subTest(name=name), self.assertRaises(policy.PolicyUnavailable):
                payment_providers.sandbox_provider(name)
        payment = self.created()
        self.submit(payment)
        with self.assertRaises(policy.PolicyUnavailable):
            payments.receive_webhook(payment_providers.sandbox_provider(), b"{}", {})

    def test_bad_signature_and_signed_replay_are_fail_closed_and_journal_safe(self):
        payment = self.created()
        adapter = SignedTestAdapter()
        self.submit(payment, adapter)
        outcome = self.adapter_outcome(payment)
        adapter.remote[outcome.provider_reference] = outcome
        raw = adapter.body(outcome)
        with self.assertRaises(policy.PolicyUnavailable):
            payments.receive_webhook(adapter, raw, {"x-test-signature": "forged"})
        self.assertFalse(PaymentWebhookReceipt.objects.exists())

        headers = {"x-test-signature": adapter.signature(raw)}
        first = payments.receive_webhook(adapter, raw, headers)
        replay = payments.receive_webhook(adapter, raw, headers)
        self.assertEqual((first.id, replay.id), (payment.id, payment.id))
        self.assertEqual((PaymentWebhookReceipt.objects.count(), Journal.objects.count(),
                          PaymentFact.objects.count()), (1, 1, 1))

        changed = self.adapter_outcome(payment, amount_minor=payment.amount_minor + 1,
                                       event_id=outcome.event_id, occurred_at=outcome.occurred_at)
        adapter.remote[outcome.provider_reference] = changed
        changed_raw = adapter.body(changed)
        with self.assertRaises(ledger.LedgerError) as raised:
            payments.receive_webhook(
                adapter, changed_raw, {"x-test-signature": adapter.signature(changed_raw)})
        self.assertEqual(raised.exception.code, "provider_webhook_conflict")
        self.assertEqual(Journal.objects.count(), 1)

    def test_webhook_verification_and_server_retrieval_must_agree(self):
        payment = self.created()
        adapter = SignedTestAdapter()
        self.submit(payment, adapter)
        verified = self.adapter_outcome(payment)
        adapter.remote[verified.provider_reference] = self.adapter_outcome(
            payment, amount_minor=payment.amount_minor + 1, event_id=verified.event_id,
            occurred_at=verified.occurred_at)
        raw = adapter.body(verified)
        with self.assertRaises(ledger.LedgerError) as raised:
            payments.receive_webhook(
                adapter, raw, {"x-test-signature": adapter.signature(raw)})
        self.assertEqual(raised.exception.code, "provider_retrieve_mismatch")
        self.assertEqual((PaymentWebhookReceipt.objects.count(), Journal.objects.count(),
                          PaymentFact.objects.count()), (0, 0, 0))

    def test_outcomes_cannot_precede_submission_or_exceed_the_sandbox_clock_skew(self):
        payment = self.created()
        adapter = payment_providers.sandbox_provider()
        received = timezone.now()
        submission = self.submit(payment, adapter, now=received)
        too_early = self.adapter_outcome(
            payment, occurred_at=submission.submitted_at - timedelta(microseconds=1))
        with self.assertRaises(ledger.LedgerError) as raised:
            payments.record_provider_outcome(
                payment.id, adapter, too_early, received_at=received)
        self.assertEqual(raised.exception.code, "provider_outcome_before_submission")

        too_future = self.adapter_outcome(
            payment, occurred_at=received + adapter.max_future_clock_skew + timedelta(microseconds=1))
        with self.assertRaises(ledger.LedgerError) as raised:
            payments.record_provider_outcome(
                payment.id, adapter, too_future, received_at=received)
        self.assertEqual(raised.exception.code, "provider_outcome_future")
        self.assertFalse(PaymentProviderOutcome.objects.exists())

    def test_repeated_failure_compares_reason_and_timestamp(self):
        payment = self.created()
        adapter = payment_providers.sandbox_provider()
        received = timezone.now()
        self.submit(payment, adapter, now=received)
        first = self.adapter_outcome(payment, state="failed", occurred_at=received,
                                     reason_code="sandbox_declined")
        payments.record_provider_outcome(payment.id, adapter, first, received_at=received)
        repeated = payments.record_provider_outcome(
            payment.id, adapter, first, received_at=received)
        self.assertEqual(repeated.failure_code, "sandbox_declined")
        for contradictory in (
            self.adapter_outcome(payment, state="failed", occurred_at=received + timedelta(seconds=1),
                                 reason_code="sandbox_declined"),
            self.adapter_outcome(payment, state="failed", occurred_at=received,
                                 reason_code="insufficient_funds"),
        ):
            with self.subTest(contradictory=contradictory), self.assertRaises(ledger.LedgerError) as raised:
                payments.record_provider_outcome(
                    payment.id, adapter, contradictory, received_at=received + timedelta(seconds=2))
            self.assertEqual(raised.exception.code, "payment_settled")
        self.assertEqual((PaymentProviderOutcome.objects.count(), Journal.objects.count()), (1, 0))

    def test_daily_reconciliation_records_matching_unmatched_and_exception_without_posting(self):
        matching = self.created()
        exception = self.another_payment()
        missing = self.another_payment()
        adapter = payment_providers.sandbox_provider()
        day = timezone.now().astimezone(UTC).date() - timedelta(days=1)
        submitted = datetime.combine(day - timedelta(days=1), time(23, 59), tzinfo=UTC)
        now = datetime.combine(day, time(0, 15), tzinfo=UTC)
        for payment in (matching, exception, missing):
            self.submit(payment, adapter, now=submitted)
        payments.settle(matching.id, "succeeded", now=now)
        payments.settle(exception.id, "succeeded", now=now)
        payments.settle(missing.id, "failed", now=now)
        journals = Journal.objects.count()
        missing_reference = f"sandbox:{missing.id}"
        matching_reference = f"sandbox:{matching.id}"
        exception_reference = f"sandbox:{exception.id}"
        entries = [
            payment_providers.ReconciliationEntry(
                matching_reference, "succeeded", matching.amount_minor, matching.currency, now),
            payment_providers.ReconciliationEntry(
                exception_reference, "succeeded", exception.amount_minor + 1, exception.currency, now),
            payment_providers.ReconciliationEntry(
                "sandbox:unknown-reference", "failed", exception.amount_minor, exception.currency,
                now, "sandbox_declined"),
        ]
        statement = self.statement(day, entries)
        run = payments.reconcile_daily(adapter, day, statement)
        records = {record.provider_reference: record for record in run.records.all()}
        self.assertEqual(
            (records[matching_reference].state, records[exception_reference].state,
             records[missing_reference].state, records["sandbox:unknown-reference"].state),
            ("matching", "exception", "unmatched", "unmatched"),
        )
        self.assertIn("amount_minor_mismatch", records[exception_reference].reason_codes)
        self.assertEqual(Journal.objects.count(), journals)

        rerun = payments.reconcile_daily(adapter, day, statement)
        self.assertEqual((rerun.id, PaymentReconciliationRun.objects.count(),
                          PaymentReconciliationRecord.objects.count()), (run.id, 1, 4))
        correction = payments.reconcile_daily(
            adapter, day, self.statement(day, entries[:-1]))
        self.assertEqual((correction.revision, correction.supersedes_id,
                          PaymentReconciliationRun.objects.count()), (2, run.id, 2))
        self.assertEqual(Journal.objects.count(), journals)

    def test_duplicate_statement_lines_are_exceptions_and_days_must_be_complete(self):
        payment = self.created()
        adapter = payment_providers.sandbox_provider()
        day = timezone.now().astimezone(UTC).date() - timedelta(days=1)
        occurred = datetime.combine(day, time(2), tzinfo=UTC)
        submitted = occurred - timedelta(minutes=1)
        self.submit(payment, adapter, now=submitted)
        payments.settle(payment.id, "succeeded", now=occurred)
        entry = payment_providers.ReconciliationEntry(
            f"sandbox:{payment.id}", "succeeded", payment.amount_minor, payment.currency, occurred)
        duplicate = self.statement(day, [entry, entry])
        run = payments.reconcile_daily(adapter, day, duplicate)
        record = run.records.get()
        self.assertEqual((record.state, record.reason_codes), (
            PaymentReconciliationRecord.State.EXCEPTION, ["duplicate_provider_statement_line"]))
        for incomplete in (day + timedelta(days=1), day + timedelta(days=2)):
            with self.subTest(incomplete=incomplete), self.assertRaises(ledger.LedgerError) as raised:
                payments.reconcile_daily(adapter, incomplete, self.statement(incomplete, []))
            self.assertEqual(raised.exception.code, "reconciliation_day_incomplete")
        wrong_day = payment_providers.ReconciliationEntry(
            f"sandbox:{payment.id}", "succeeded", payment.amount_minor, payment.currency,
            occurred - timedelta(days=1))
        with self.assertRaises(ledger.LedgerError) as raised:
            payments.reconcile_daily(
                adapter, day, self.statement(day, [wrong_day]))
        self.assertEqual(raised.exception.code, "provider_statement_day_mismatch")

    def test_first_reconciliation_creation_retries_a_conflicted_day_lock_without_lookup_errors(self):
        adapter = payment_providers.sandbox_provider()
        day = timezone.now().astimezone(UTC).date() - timedelta(days=1)
        statement = self.statement(day, [])
        real_create = PaymentReconciliationRun.objects.create
        attempts = {"count": 0}

        def conflicted_once(*args, **kwargs):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise IntegrityError("simulated first-insert race")
            return real_create(*args, **kwargs)

        with patch.object(PaymentReconciliationRun.objects, "create", side_effect=conflicted_once):
            run = payments.reconcile_daily(adapter, day, statement)
        self.assertEqual((run.revision, attempts["count"],
                          PaymentReconciliationRun.objects.filter(
                              provider="sandbox", reconciliation_date=day).count()), (1, 2, 1))

    def test_reconciliation_verifies_the_actual_journal_contract(self):
        payment = self.created()
        adapter = payment_providers.sandbox_provider()
        day = timezone.now().astimezone(UTC).date() - timedelta(days=1)
        occurred = datetime.combine(day, time(5), tzinfo=UTC)
        self.submit(payment, adapter, now=occurred - timedelta(seconds=1))
        settled = payments.settle(payment.id, "succeeded", now=occurred)
        outcome = settled.provider_outcome
        self.assertEqual(payments._journal_reasons(settled, outcome), [])
        wrong_template = {
            **PAYMENT_POLICY["business_event_templates"][payments.TEMPLATE],
            "template": "OTHER-TEMPLATE",
            "lines": [
                {**line, "account": "9999"} if index == 0 else line
                for index, line in enumerate(
                    PAYMENT_POLICY["business_event_templates"][payments.TEMPLATE]["lines"])
            ],
        }
        changed_policy = {
            **PAYMENT_POLICY,
            "business_event_templates": {payments.TEMPLATE: wrong_template},
        }
        entry = payment_providers.ReconciliationEntry(
            f"sandbox:{payment.id}", "succeeded", payment.amount_minor, payment.currency, occurred)
        before = Journal.objects.count()
        with override_settings(FINANCE_POLICY=changed_policy):
            run = payments.reconcile_daily(adapter, day, self.statement(day, [entry]))
        record = run.records.get()
        self.assertEqual(record.state, PaymentReconciliationRecord.State.EXCEPTION)
        self.assertTrue({"journal_template_mismatch", "journal_postings_mismatch",
                         "journal_policy_hash_mismatch"} <= set(record.reason_codes))
        self.assertEqual(Journal.objects.count(), before)

    def test_sandbox_reconciliation_command_reports_without_creating_a_journal(self):
        payment = self.created()
        day = timezone.now().astimezone(UTC).date() - timedelta(days=1)
        now = datetime.combine(day, time(4), tzinfo=UTC)
        self.submit(payment, now=now - timedelta(minutes=1))
        payments.settle(payment.id, "succeeded", now=now)
        before = Journal.objects.count()
        entry = payment_providers.ReconciliationEntry(
            f"sandbox:{payment.id}", "succeeded", payment.amount_minor, payment.currency, now)
        with TemporaryDirectory() as directory:
            statement_path = Path(directory) / "provider-statement.json"
            statement_path.write_bytes(self.statement(day, [entry]))
            out = io.StringIO()
            call_command("reconcile_sandbox_payments", day.isoformat(), str(statement_path), stdout=out)
        self.assertIn("revision 1 matching 1 unmatched 0 exception 0", out.getvalue())
        self.assertEqual(Journal.objects.count(), before)

"""P5-02 (#314): revenue records and Points snapshots only from signed, verified producer events (FN-R-009, FN-R-010,
FN-R-020, FN-R-021). Currencies and amounts here are test data, not approved values."""
import uuid
from pathlib import Path

from django.db import DatabaseError, IntegrityError, transaction
from django.test import override_settings
from service import event_signing, inbox, policy
from service.models import InboxEvent, Journal, PointsSnapshot, Posting, RevenueRecord, ViewsSnapshot

from .signing import SignedEvents
from .support import LedgerTestCase

ROOT = Path(__file__).resolve().parents[3]


class SharedSigningCodeTests(LedgerTestCase):
    def test_finance_carries_the_identical_shared_event_signing_copy(self):
        finance = (ROOT / "services/finance/service/event_signing.py").read_text()
        self.assertEqual(finance, (ROOT / "services/identity/service/event_signing.py").read_text())


class RevenueRecordTests(SignedEvents, LedgerTestCase):
    def counts(self):
        return InboxEvent.objects.count(), RevenueRecord.objects.count(), ViewsSnapshot.objects.count()

    def test_a_signed_invoice_creates_one_recorded_revenue_record_and_posts_nothing(self):
        message = self.invoice("12.34")
        self.assertEqual(inbox.receive(*message), "accepted")
        record = RevenueRecord.objects.get()
        data = message[2]["data"]
        self.assertEqual((record.producer, record.provider_reference, record.source_class, record.state),
                         ("advertising", f"invoice:{data['invoice_id']}", "direct_advertising", "recorded"))
        self.assertEqual((record.currency, record.amount_minor, str(record.evidence_id), record.evidence_hash),
                         ("USD", 1234, data["fact_set_id"], data["fact_set_hash"]))
        self.assertEqual(record.inbox_event.envelope_digest, event_signing.body_digest(message[2]))
        # Recognition needs DR-FIN-12: a recorded fact is not a journal.
        self.assertEqual((Journal.objects.count(), Posting.objects.count()), (0, 0))

    def test_redelivery_of_the_same_event_is_a_no_op(self):
        message = self.invoice()
        inbox.receive(*message)
        self.assertEqual(inbox.receive(*message), "replayed")
        self.assertEqual(self.counts(), (1, 1, 0))

    def test_an_exact_replay_is_answered_even_after_the_currency_policy_changes(self):
        message = self.invoice()
        inbox.receive(*message)
        with override_settings(FINANCE_POLICY={}):
            self.assertEqual(inbox.receive(*message), "replayed")
        self.assertEqual(self.counts(), (1, 1, 0))

    def test_the_same_event_id_with_a_different_envelope_is_a_conflict(self):
        first = self.invoice("10.00")
        inbox.receive(*first)
        altered = self.invoice("11.00", event_id=first[0])
        with self.assertRaises(inbox.EventConflict):
            inbox.receive(*altered)
        self.assertEqual(self.counts(), (1, 1, 0))
        self.assertEqual(RevenueRecord.objects.get().amount_minor, 1000)

    def test_a_new_event_restating_the_same_invoice_is_a_duplicate_never_a_second_record(self):
        invoice_id = uuid.uuid4()
        first = self.invoice("10.00", invoice_id=invoice_id)
        inbox.receive(*first)
        again = self.message(inbox.INVOICE_ISSUED, first[2]["data"], producer="advertising")
        self.assertEqual(inbox.receive(*again), "duplicate")
        self.assertEqual(self.counts(), (2, 1, 0))
        with self.assertRaises(inbox.EventConflict):
            inbox.receive(*self.invoice("10.01", invoice_id=invoice_id))
        self.assertEqual(self.counts(), (2, 1, 0))

    def test_amounts_are_exact_and_never_rounded(self):
        for amount, currency in (("12.345", "USD"), ("0", "USD"), ("0.00", "USD"), ("-1.00", "USD"), ("1e3", "USD"),
                                 ("5.00", "EUR")):
            with self.subTest(amount=amount, currency=currency), self.assertRaises(inbox.InvalidEvent):
                inbox.receive(*self.invoice(amount, currency))
        inbox.receive(*self.invoice("7", "LRD"))
        self.assertEqual(RevenueRecord.objects.get().amount_minor, 700)
        self.assertEqual(self.counts(), (1, 1, 0))

    def test_a_message_outside_the_contract_is_refused_and_writes_nothing(self):
        good = self.invoice()[2]["data"]
        for data in ({**good, "extra": "x"}, {k: v for k, v in good.items() if k != "fact_set_hash"},
                     {**good, "invoice_id": good["invoice_id"].upper()}, {**good, "fact_set_hash": "zz" * 32},
                     {**good, "money": {"amount": "1.00"}}):
            with self.subTest(data=data), self.assertRaises(inbox.InvalidEvent):
                inbox.receive(*self.message(inbox.INVOICE_ISSUED, data, producer="advertising"))
        self.assertEqual(self.counts(), (0, 0, 0))

    @override_settings(FINANCE_POLICY={})
    def test_without_the_currency_policy_the_event_waits_and_nothing_is_written(self):
        with self.assertRaises(policy.PolicyUnavailable):
            inbox.receive(*self.invoice())
        self.assertEqual(self.counts(), (0, 0, 0))

    def test_a_revenue_record_cannot_change_its_amount_or_be_deleted(self):
        inbox.receive(*self.invoice("10.00"))
        record = RevenueRecord.objects.get()
        for change in ({"amount_minor": 1}, {"currency": "LRD"}, {"provider_reference": "invoice:other"}):
            with self.subTest(change=change), self.assertRaises((IntegrityError, DatabaseError)), \
                    transaction.atomic():
                RevenueRecord.objects.filter(pk=record.pk).update(**change)
        with self.assertRaises((IntegrityError, DatabaseError)), transaction.atomic():
            RevenueRecord.objects.filter(pk=record.pk).delete()
        with self.assertRaises((IntegrityError, DatabaseError)), transaction.atomic():
            InboxEvent.objects.filter(pk=record.inbox_event_id).update(envelope_digest="0" * 64)
        self.assertEqual(RevenueRecord.objects.get().amount_minor, 1000)


class InboxAuthorizationTests(SignedEvents, LedgerTestCase):
    """Only the allowed producer, signing for Finance with a trusted key, can create anything (FN-R-009)."""

    def assertRefused(self, message):
        with self.assertRaises(event_signing.UnverifiedEvent):
            inbox.receive(*message)
        self.assertEqual((InboxEvent.objects.count(), RevenueRecord.objects.count()), (0, 0))

    def test_an_unsigned_message_is_refused(self):
        self.assertRefused(self.invoice()[:3] + [None])

    def test_a_message_signed_for_another_service_is_refused(self):
        self.assertRefused(self.invoice(audience="events"))

    def test_only_advertising_may_send_an_invoice_and_only_engagement_a_views_snapshot(self):
        self.assertRefused(self.invoice(producer="events"))
        self.assertRefused(self.invoice(producer="points"))
        self.assertRefused(self.snapshot_event(uuid.uuid4(), "2026-11", "ab" * 32, producer="advertising"))
        self.assertRefused(self.snapshot_event(uuid.uuid4(), "2026-11", "ab" * 32, producer="points"))

    def test_a_points_snapshot_is_no_longer_accepted_as_a_basis(self):
        """DEC-P2-27 O11: the allocation basis is qualified views per creator, never Points."""
        with self.assertRaises(event_signing.UnverifiedEvent):
            inbox.receive(*self.points_snapshot_event(uuid.uuid4(), uuid.uuid4(), "ab" * 32))
        self.assertEqual((InboxEvent.objects.count(), PointsSnapshot.objects.count()), (0, 0))

    def test_a_producer_cannot_sign_in_another_producers_name(self):
        self.assertRefused(self.invoice(signer="events"))

    def test_an_untrusted_key_is_refused(self):
        message = self.invoice()
        message[3] = {**message[3], "key_id": "advertising-unknown"}
        self.assertRefused(message)

    def test_a_tampered_envelope_is_refused(self):
        message = self.invoice("10.00")
        message[2] = {**message[2], "data": {**message[2]["data"], "money": {"amount": "99.00", "currency": "USD"}}}
        self.assertRefused(message)

    def test_an_event_type_finance_does_not_consume_is_refused(self):
        self.assertRefused(self.message("kolovibe.finance.payment.succeeded.v1", {"x": "y"}, producer="events"))


class SnapshotAnnouncementTests(SignedEvents, LedgerTestCase):
    def test_a_signed_snapshot_is_recorded_once_and_can_never_be_restated(self):
        snapshot, period = uuid.uuid4(), "2026-11"
        message = self.snapshot_event(snapshot, period, "ab" * 32)
        self.assertEqual(inbox.receive(*message), "accepted")
        self.assertEqual(inbox.receive(*message), "replayed")
        self.assertEqual(inbox.receive(*self.snapshot_event(snapshot, period, "ab" * 32)), "duplicate")
        with self.assertRaises(inbox.EventConflict):
            inbox.receive(*self.snapshot_event(snapshot, period, "cd" * 32))
        stored = ViewsSnapshot.objects.get()
        self.assertEqual((stored.period, stored.rule_version, stored.snapshot_hash),
                         (period, "qualified_views_v1", "ab" * 32))
        with self.assertRaises((IntegrityError, DatabaseError)), transaction.atomic():
            ViewsSnapshot.objects.filter(pk=snapshot).update(snapshot_hash="cd" * 32)

    def test_one_finalized_snapshot_per_month_and_a_malformed_month_is_refused(self):
        inbox.receive(*self.snapshot_event(uuid.uuid4(), "2026-11", "ab" * 32))
        with self.assertRaises(inbox.EventConflict):
            inbox.receive(*self.snapshot_event(uuid.uuid4(), "2026-11", "ab" * 32))
        for month in ("2026-13", "2026-1", "26-11", "2026-11-01", 202611):
            with self.subTest(month=month), self.assertRaises(inbox.InvalidEvent):
                inbox.receive(*self.snapshot_event(uuid.uuid4(), month, "ab" * 32))
        self.assertEqual(ViewsSnapshot.objects.count(), 1)

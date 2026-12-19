"""Audit BE-26: the read-only staff queue of invalid-traffic signals (ad_fraud grant, MFA staff, no member access)."""
from uuid import uuid4

from django.test import override_settings

from service.models import AdvertisingGrant, AuditEvent, FraudSignal

from .test_delivery import consenting, live
from .test_measurement import MEASURED, MeasurementTestCase


@override_settings(ADVERTISING_POLICY=MEASURED)
class FraudSignalQueueTests(MeasurementTestCase):
    def setUp(self):
        super().setUp()
        bodies = [self.decide() for _ in range(3)]  # the third impression is over the account's hourly rate
        with live(), consenting(self.viewer):
            for body in bodies:
                self.impression(body)
        self.signal = FraudSignal.objects.get()
        self.staff = uuid4()

    def grant(self, account, scope=None, kind="ad_fraud"):
        AdvertisingGrant.objects.create(account_id=account, grant=kind, scope_id=scope, reason_code="pilot_cohort",
                                        requested_by_account_id=uuid4(), approved_by_account_id=uuid4())

    def queue(self, actor=None, role="moderator", mfa=True, verified=True, **data):
        return self.call("fraud_signal_queue", data, actor=actor or self.staff, role=role, mfa=mfa,
                         verified=verified, key=None)

    def case(self, signal_id=None, actor=None, role="moderator"):
        return self.call("fraud_signal_case", {"signal_id": str(signal_id or self.signal.id)},
                         actor=actor or self.staff, role=role, mfa=True, key=None)

    def test_a_granted_staff_member_reads_ids_and_the_rule_only_and_every_read_is_audited(self):
        self.grant(self.staff)
        expected = {"id": str(self.signal.id), "subject_type": "campaign", "subject_id": self.campaign["id"],
                    "state": "open", "reason_code": "excess_rate", "version": 1, "claimed_by": None,
                    "created_at": self.signal.created_at.isoformat()}
        for role in ("moderator", "administrator"):
            with self.subTest(role):
                self.assertEqual(self.queue(role=role), (200, {"items": [expected], "next_cursor": None}))
                self.assertEqual(self.case(role=role), (200, expected))
        kinds = list(AuditEvent.objects.filter(actor_id=self.staff).values_list("kind", flat=True))
        self.assertEqual(sorted(kinds), ["advertising.fraud_case_read"] * 2 + ["advertising.fraud_queue_read"] * 2)

    def test_without_an_ad_fraud_grant_the_queue_is_refused_and_a_signal_is_unknown(self):
        self.grant(self.staff, kind="ad_review")
        self.assertEqual(self.queue()[1]["code"], "review_grant_required")
        self.assertEqual(self.case()[0], 404)
        self.assertFalse(AuditEvent.objects.filter(actor_id=self.staff).exists())

    def test_a_grant_scoped_to_another_advertiser_shows_nothing(self):
        self.grant(self.staff, scope=uuid4())
        self.assertEqual(self.queue(), (200, {"items": [], "next_cursor": None}))
        self.assertEqual(self.case()[0], 404)
        self.grant(uuid4())  # an unrelated reviewer's grant changes nothing for this one
        self.grant(self.staff, scope=self.org)
        self.assertEqual(len(self.queue()[1]["items"]), 1)

    def test_a_current_or_past_member_of_the_advertiser_never_sees_its_signals(self):
        self.grant(self.owner)
        self.assertEqual(self.queue(actor=self.owner, role="administrator"), (200, {"items": [], "next_cursor": None}))
        self.assertEqual(self.case(actor=self.owner, role="administrator")[0], 404)

    def test_customers_sessions_without_mfa_or_verified_email_and_bad_input_are_refused(self):
        self.grant(self.staff)
        self.assertEqual(self.queue(role="viewer")[0], 403)
        self.assertEqual(self.queue(mfa=False)[0], 403)
        self.assertEqual(self.queue(verified=False)[0], 403)
        self.assertEqual(self.queue(limit=1000)[0], 400)
        self.assertEqual(self.queue(state="dismissed")[0], 400)
        self.assertEqual(self.case(signal_id=uuid4())[0], 404)
        self.assertEqual(self.call("fraud_signal_case", {"signal_id": "x"}, actor=self.staff, role="moderator",
                                   mfa=True, key=None)[0], 400)

    def test_reads_change_nothing_and_only_open_signals_are_queued(self):
        self.grant(self.staff)
        self.queue()
        self.case()
        self.signal.refresh_from_db()
        self.assertEqual(self.signal.state, "open")
        FraudSignal.objects.filter(pk=self.signal.pk).update(state="released")
        self.assertEqual(self.queue()[1]["items"], [])
        self.assertEqual(self.case()[1]["state"], "resolved")

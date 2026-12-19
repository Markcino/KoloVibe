"""Issue 319: sandbox ticket refunds (DEC-P2-27 O2; EV-R-060 to EV-R-064; DR-EV-25 to DR-EV-27).

Events decides which tickets a refund names and whether it may go ahead; Finance alone moves money, and Events
changes refund, ticket and order state only on Finance's signed refund facts. The reason-code vocabularies and the
policy version are the live DEC-P2-30 P4 keys; without them the operations answer 503.
"""
import json
from datetime import timedelta
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone

from service import refunds
from service.event_signing import UnverifiedEvent
from service.models import (AuditEvent, Event, EventRefundTerms, EventsGrant, FinanceFact, Order, RefundRequest,
                            RefundRequestTicket, Ticket)

from .support import proof
from .test_finance_facts import ROGUE_KEY
from .test_tickets_checkin import CHECKIN_POLICY, LIVE, CheckinTestCase, _live_events_policy

REFUND_KEYS = {name: LIVE[name] for name in ("refund_until_minimum_hours_before_start",
                                             "refund_second_approver_above_minor")}
# DEC-P2-30 P4 (and the DEC-P2-27 O2 dispute outcomes and target): the live keys, read from the policy file.
P4_KEYS = {name: LIVE[name] for name in ("events_refunds_policy_version", "refund_request_reason_codes",
                                         "refund_review_outcome_codes", "dispute_reason_codes", "dispute_outcomes",
                                         "dispute_target_days")}
REFUND_POLICY = {**CHECKIN_POLICY, **REFUND_KEYS, **P4_KEYS}
POLICY_VERSION = P4_KEYS["events_refunds_policy_version"]
SETTLED, FAILED = "kolovibe.finance.refund.settled.v1", "kolovibe.finance.refund.failed.v1"
CLAIM, DECIDE = "p2_post_admin_refunds_id_claim", "p2_post_admin_refunds_id_decision"
P2_REFUND = {"id", "state", "version", "order_id", "payment_id", "money", "reason_code", "created_at", "kind",
             "ticket_ids", "approvals", "approvals_required"}


@override_settings(EVENTS_POLICY=REFUND_POLICY)
class RefundTestCase(CheckinTestCase):
    def setUp(self):
        super().setUp()
        self.order_row = Order.objects.get(pk=self.paid["id"])
        self.reviewer, self.second = uuid4(), uuid4()
        for account in (self.reviewer, self.second):
            self.review_grant(account)

    def review_grant(self, account, scope=None, grant="refund_review"):
        EventsGrant.objects.create(account_id=account, grant=grant, scope_id=scope, reason_code="pilot_cohort",
                                   requested_by_account_id=uuid4(), approved_by_account_id=uuid4())

    def terms(self, policy="refund_until", hours=20):
        EventRefundTerms.objects.create(event_id=self.event, policy=policy, set_by_account_id=self.owner,
                                        refund_until=timezone.now() + timedelta(hours=hours)
                                        if policy == "refund_until" else None)

    def ask(self, tickets, actor=None, order=None, reason="cannot_attend"):
        return self.call("refund_request", {"order_id": order or self.paid["id"], "ticket_ids": [str(t.id) for t in
                                                                                                tickets],
                                            "reason_code": reason}, actor=actor or self.buyer)

    def staff(self, operation, data, actor=None, purpose=None, attest=True, **kwargs):
        step_up = proof(purpose, data["refund_id"], data) if purpose and attest else None
        return self.call(operation, data, actor=actor or self.reviewer, role="moderator", mfa=True,
                         step_up=step_up, **kwargs)

    def claim(self, refund_id, actor=None, attest=True):
        version = RefundRequest.objects.get(pk=refund_id).version
        return self.staff("refund_review_claim", {"refund_id": str(refund_id), "version": version}, actor, CLAIM,
                          attest)

    def decide(self, refund_id, outcome="approve", actor=None, attest=True, policy_version=POLICY_VERSION, reason="within_terms"):
        version = RefundRequest.objects.get(pk=refund_id).version
        data = {"refund_id": str(refund_id), "outcome": outcome, "reason_code": reason,
                "policy_version": policy_version, "version": version}
        return self.staff("refund_review_decide", data, actor, DECIDE, attest)

    def settled(self, refund, money=None, order_id=None, version=2, event_id=None, key=None, refund_id=None):
        refund_id = str(refund_id or refund.id)
        data = {"order_id": order_id or str(refund.order_id), "refund_id": refund_id, "journal_id": str(uuid4()),
                "money": money or {"amount": f"{refund.amount_minor / 100:.2f}", "currency": refund.currency}}
        return self.fact(None, SETTLED, payment=refund_id, data=data, aggregate=refund_id, version=version, event_id=event_id,
                         key=key)

    def failed(self, refund, version=2):
        data = {"order_id": str(refund.order_id), "refund_id": str(refund.id), "failure_class": "sandbox_declined"}
        return self.fact(None, FAILED, payment=str(refund.id), data=data, aggregate=str(refund.id), version=version)


class TermsTests(RefundTestCase):
    def new_event(self, starts=48):
        later = lambda hours: (timezone.now() + timedelta(hours=hours)).isoformat()  # noqa: E731
        status, event = self.call("event_create", {"organizer_id": self.org, "title": "Riverside Theatre",
                                                   "starts_at": later(starts), "ends_at": later(starts + 3),
                                                   "timezone": "Africa/Monrovia"}, actor=self.manager)
        self.assertEqual(status, 202, event)
        return event["id"]

    def set_terms(self, event, actor=None, **data):
        return self.call("event_refund_terms_set", {"organizer_id": self.org, "event_id": event, **data},
                         actor=actor or self.owner)

    def test_the_owner_chooses_refund_until_at_least_the_policy_hours_before_the_start(self):
        event = self.new_event()
        ok = (timezone.now() + timedelta(hours=23)).isoformat()
        too_late = (timezone.now() + timedelta(hours=25)).isoformat()
        status, body = self.set_terms(event, policy="refund_until", refund_until=too_late)
        self.assertEqual((status, body["code"]), (409, "refund_deadline_invalid"))
        self.assertEqual(self.set_terms(event, actor=self.manager, policy="no_refund")[0], 404)  # owner only
        self.assertEqual(self.set_terms(event, policy="refund_until")[0], 400)  # a deadline is required
        self.assertEqual(self.set_terms(event, policy="no_refund", refund_until=ok)[0], 400)
        status, body = self.set_terms(event, policy="refund_until", refund_until=ok)
        self.assertEqual((status, body["policy"], body["version"]), (202, "refund_until", 1))
        status, body = self.set_terms(event, policy="no_refund")
        self.assertEqual((status, body["policy"], body["refund_until"], body["version"]), (202, "no_refund", None, 2))

    def test_terms_are_locked_once_the_event_has_an_order_and_fail_closed_without_policy(self):
        status, body = self.set_terms(self.event, policy="no_refund")
        self.assertEqual((status, body["code"]), (409, "refund_terms_locked"))
        policy = {k: v for k, v in REFUND_POLICY.items() if k != "refund_until_minimum_hours_before_start"}
        with override_settings(EVENTS_POLICY=policy):
            self.assertEqual(self.set_terms(self.new_event(), policy="no_refund")[0], 503)


class BuyerRefundTests(RefundTestCase):
    def test_inside_the_window_the_rule_approves_and_the_platform_fee_is_kept(self):
        self.terms()
        general = [t for t in self.tickets if str(t.ticket_type_id) == self.general["id"]]
        shown_before = self.credential(general[0])
        status, body = self.ask(general[:1])
        self.assertEqual(status, 202, body)
        self.assertEqual(set(body) - {"approvals", "approvals_required"}, P2_REFUND - {"approvals",
                                                                                     "approvals_required"})
        self.assertEqual((body["state"], body["kind"], body["money"]), ("approved", "buyer_request",
                                                                       {"amount": "10.00", "currency": "USD"}))
        refund = RefundRequest.objects.get()
        self.assertEqual((refund.include_fee, refund.approved_by_rule, refund.requested_by_account_id),
                         (False, True, self.buyer))
        self.assertEqual(Order.objects.get(pk=self.paid["id"]).state, "refund_pending")
        # In flight, the ticket shows no credential and never admits; the others still do.
        status, body = self.call("ticket_credential", {"ticket_id": str(general[0].id)}, actor=self.buyer)
        self.assertEqual((status, body["code"]), (409, "ticket_not_valid"))
        other = self.credential(general[1])
        self.happening()
        self.assertEqual(self.scan(shown_before)[1]["result"], "refunded")
        self.assertEqual(self.scan(other)[1]["result"], "admitted")
        self.assertEqual(self.call("refund_get", {"refund_id": str(refund.id)}, actor=self.buyer)[0], 200)
        self.assertEqual(self.call("refund_get", {"refund_id": str(refund.id)}, actor=uuid4())[0], 404)

    def test_without_terms_or_after_the_deadline_the_request_goes_to_review(self):
        status, body = self.ask(self.tickets[:1])
        self.assertEqual((status, body["state"]), (202, "under_review"))
        self.terms(policy="no_refund")
        status, body = self.ask(self.tickets[1:2])
        self.assertEqual((status, body["state"]), (202, "under_review"))

    def test_only_the_buyer_of_issued_tickets_of_this_order_with_no_open_refund_may_ask(self):
        self.assertEqual(self.ask(self.tickets[:1], actor=uuid4())[0], 404)  # another account's order
        stranger = self.ordered(((self.general, 1)), actor=uuid4())
        self.assertEqual(self.ask(self.tickets[:1], order=stranger["id"])[0], 404)
        self.assertEqual(self.ask(self.tickets[:1], reason="not_a_code")[0], 400)
        self.assertEqual(self.call("refund_request", {"order_id": self.paid["id"], "ticket_ids": [],
                                                      "reason_code": "cannot_attend"}, actor=self.buyer)[0], 400)
        self.assertEqual(self.ask(self.tickets[:1])[0], 202)
        status, body = self.ask(self.tickets[:2])
        self.assertEqual((status, body["code"]), (409, "refund_exists"))
        Ticket.objects.filter(pk=self.tickets[2].pk).update(state="admitted", admitted_at=timezone.now(),
                                                             admitted_by_account_id=self.owner)
        status, body = self.ask(self.tickets[2:])
        self.assertEqual((status, body["code"]), (409, "ticket_not_refundable"))
        self.assertEqual(RefundRequest.objects.count(), 1)

    def test_the_operations_fail_closed_without_the_policy_values(self):
        for missing in ("refund_until_minimum_hours_before_start", "refund_request_reason_codes"):
            with self.subTest(missing=missing), override_settings(
                    EVENTS_POLICY={k: v for k, v in REFUND_POLICY.items() if k != missing}):
                self.assertEqual(self.ask(self.tickets[:1])[0], 503)
        self.assertFalse(RefundRequest.objects.exists())

    def test_the_database_allows_one_open_refund_per_ticket_and_never_a_self_approver(self):
        self.assertEqual(self.ask(self.tickets[:1])[0], 202)
        refund = RefundRequest.objects.get()
        with self.assertRaises(IntegrityError), transaction.atomic():
            other = RefundRequest.objects.create(
                order=refund.order, event=refund.event, organizer=refund.organizer, account_id=refund.account_id,
                requested_by_account_id=refund.account_id, kind="buyer_request", state="under_review",
                reason_code="cannot_attend", currency="USD", amount_minor=1)
            RefundRequestTicket.objects.create(refund=other, ticket=self.tickets[0], ticket_type_id=uuid4(),
                                               unit_price_minor=1)
        for field in ("first_approver_account_id", "second_approver_account_id"):
            with self.subTest(field=field), self.assertRaises(IntegrityError), transaction.atomic():
                RefundRequest.objects.filter(pk=refund.pk).update(**{field: refund.requested_by_account_id})


class ReviewTests(RefundTestCase):
    def requested(self, tickets=None, actor=None, order=None):
        status, body = self.ask(tickets or self.tickets[:1], actor=actor, order=order)
        self.assertEqual((status, body["state"]), (202, "under_review"))
        return body["id"]

    def test_a_reviewer_with_mfa_and_step_up_claims_and_approves_at_or_below_the_threshold(self):
        refund_id = self.requested()
        status, body = self.staff("refund_review_queue", {})
        self.assertEqual((status, [r["id"] for r in body["items"]]), (200, [refund_id]))
        self.assertEqual(self.claim(refund_id, attest=False)[1]["code"], "step_up_required")
        self.assertEqual(self.decide(refund_id)[1]["code"], "claim_required")
        self.assertEqual(self.claim(refund_id)[0], 202)
        self.assertEqual(self.claim(refund_id, actor=self.second)[0], 409)  # already claimed
        self.assertEqual(self.decide(refund_id, attest=False)[1]["code"], "step_up_required")
        self.assertEqual(self.decide(refund_id, policy_version="old")[1]["code"], "policy_version_mismatch")
        self.assertEqual(self.decide(refund_id, actor=self.second)[1]["code"], "claim_required")
        status, body = self.decide(refund_id)
        self.assertEqual((status, body["state"], body["approvals"], body["approvals_required"]),
                         (202, "approved", 1, 1))
        self.assertTrue(AuditEvent.objects.filter(kind="events.refund_decided").exists())

    def test_above_the_threshold_a_second_different_approver_is_required(self):
        _, gold = self.ticket_type(name="Gold", amount="75.00", total=2)
        big = self.ordered((gold, 2))
        self.assertEqual(self.deliver(self.fact(big)), "applied")
        tickets = list(Ticket.objects.filter(order_id=big["id"]).order_by("sequence"))
        refund_id = self.requested(tickets, order=big["id"])  # 150.00 > USD 100.00, fee kept
        self.assertEqual(RefundRequest.objects.get(pk=refund_id).amount_minor, 15000)
        self.claim(refund_id)
        status, body = self.decide(refund_id)
        self.assertEqual((status, body["state"], body["approvals"], body["approvals_required"]),
                         (202, "under_review", 1, 2))
        status, body = self.claim(refund_id)  # the first approver cannot also be the second
        self.assertEqual((status, body["code"]), (409, "separation_of_duties"))
        self.assertEqual(self.claim(refund_id, actor=self.second)[0], 202)
        status, body = self.decide(refund_id, actor=self.second)
        self.assertEqual((status, body["state"], body["approvals"]), (202, "approved", 2))
        row = RefundRequest.objects.get(pk=refund_id)
        self.assertEqual((row.first_approver_account_id, row.second_approver_account_id), (self.reviewer, self.second))

    def test_a_currency_without_a_threshold_cannot_be_approved(self):
        refund_id = self.requested()
        policy = {**REFUND_POLICY, "refund_second_approver_above_minor": {"LRD": 2000000}}
        self.claim(refund_id)
        with override_settings(EVENTS_POLICY=policy):
            self.assertEqual(self.decide(refund_id)[0], 503)
        self.assertEqual(RefundRequest.objects.get(pk=refund_id).state, "under_review")

    def test_the_buyer_members_ungranted_and_out_of_scope_staff_see_nothing(self):
        refund_id = self.requested()
        self.review_grant(self.buyer)
        self.review_grant(self.owner)
        scoped_elsewhere, wrong_grant, other_dispute = uuid4(), uuid4(), uuid4()
        self.review_grant(scoped_elsewhere, scope=uuid4())
        self.review_grant(wrong_grant, grant="fraud_review")
        self.review_grant(other_dispute, grant="dispute_review")
        for actor in (self.buyer, self.owner, scoped_elsewhere):
            with self.subTest(actor=actor):
                self.assertEqual(self.staff("refund_review_case", {"refund_id": refund_id}, actor=actor)[0], 404)
                self.assertEqual(self.claim(refund_id, actor=actor)[0], 404)
        for actor in (wrong_grant, other_dispute):
            self.assertEqual(self.staff("refund_review_queue", {}, actor=actor)[0], 403)
        self.assertEqual(self.staff("refund_review_queue", {}, actor=self.buyer)[1]["items"], [])
        self.assertEqual(self.call("refund_review_case", {"refund_id": refund_id}, actor=self.reviewer,
                                   role="moderator", mfa=False)[0], 403)

    def test_rejection_frees_the_tickets_for_a_later_request(self):
        refund_id = self.requested()
        self.claim(refund_id)
        status, body = self.decide(refund_id, outcome="reject")
        self.assertEqual((status, body["state"]), (202, "rejected"))
        self.assertEqual(Order.objects.get(pk=self.paid["id"]).state, "paid")
        self.assertEqual(self.ask(self.tickets[:1])[0], 202)

    def test_an_approval_never_exceeds_what_was_paid(self):
        refund_id = self.requested(self.tickets)
        RefundRequest.objects.filter(pk=refund_id).update(amount_minor=self.order_row.total_minor + 1)
        self.claim(refund_id)
        status, body = self.decide(refund_id)
        self.assertEqual((status, body["code"]), (409, "refund_exceeds_payment"))


class FinanceFactTests(RefundTestCase):
    def approved(self, tickets=None):
        self.terms()
        status, body = self.ask(tickets or self.tickets[:1])
        self.assertEqual((status, body["state"]), (202, "approved"))
        return RefundRequest.objects.get(pk=body["id"])

    def test_a_settled_fact_refunds_the_named_tickets_once(self):
        refund = self.approved()
        args = self.settled(refund)
        self.assertEqual(self.deliver(args), "applied")
        refund.refresh_from_db()
        self.assertEqual(refund.state, "refunded")
        self.assertIsNotNone(refund.journal_id)
        self.assertEqual(Ticket.objects.get(pk=self.tickets[0].pk).state, "refunded")
        self.assertEqual({t.state for t in Ticket.objects.exclude(pk=self.tickets[0].pk).filter(
            order_id=self.paid["id"])}, {"issued"})
        self.assertEqual(Order.objects.get(pk=self.paid["id"]).state, "partially_refunded")
        self.assertEqual(self.deliver(args), "duplicate")
        self.assertEqual(self.ask(self.tickets[:1])[1]["code"], "ticket_not_refundable")
        self.assertEqual(FinanceFact.objects.filter(event_type=SETTLED).count(), 1)

    def test_refunding_every_ticket_refunds_the_order(self):
        refund = self.approved(self.tickets)
        self.assertEqual(refund.amount_minor, self.order_row.subtotal_minor)  # the buyer-paid fee is kept
        self.assertEqual(self.deliver(self.settled(refund)), "applied")
        self.assertEqual(Order.objects.get(pk=self.paid["id"]).state, "refunded")

    def test_a_mismatched_cross_order_forged_or_unknown_fact_applies_nothing(self):
        refund = self.approved()
        self.assertEqual(self.deliver(self.settled(refund, order_id=str(uuid4()))), "unknown_order")
        self.assertEqual(self.deliver(self.settled(refund, refund_id=uuid4())), "unknown_order")
        with self.assertRaises(UnverifiedEvent):
            self.deliver(self.settled(refund, key=ROGUE_KEY))
        refund.refresh_from_db()
        self.assertEqual(refund.state, "approved")
        self.assertEqual(self.deliver(self.settled(refund, money={"amount": "9.99", "currency": "USD"})), "mismatch")
        refund.refresh_from_db()
        self.assertEqual(refund.state, "approved")
        self.assertEqual(Order.objects.get(pk=self.paid["id"]).state, "exception")
        self.assertEqual(Ticket.objects.get(pk=self.tickets[0].pk).state, "issued")

    def test_a_failed_fact_fails_the_refund_and_a_later_settlement_contradicts_it(self):
        refund = self.approved()
        self.assertEqual(self.deliver(self.failed(refund)), "applied")
        refund.refresh_from_db()
        self.assertEqual((refund.state, refund.failure_class), ("failed", "sandbox_declined"))
        self.assertFalse(refund.items.filter(open=True).exists())
        self.assertEqual(Order.objects.get(pk=self.paid["id"]).state, "exception")
        self.assertEqual(self.deliver(self.settled(refund, version=3)), "contradictory")
        refund.refresh_from_db()
        self.assertEqual(refund.state, "failed")
        self.assertEqual(Ticket.objects.get(pk=self.tickets[0].pk).state, "issued")

    def test_a_settlement_events_never_approved_is_never_applied(self):
        status, body = self.ask(self.tickets[:1])  # no terms: under review
        refund = RefundRequest.objects.get(pk=body["id"])
        self.assertEqual(self.deliver(self.settled(refund)), "contradictory")
        refund.refresh_from_db()
        self.assertEqual(refund.state, "under_review")
        self.assertEqual(Order.objects.get(pk=self.paid["id"]).state, "exception")

    def test_an_older_fact_after_a_newer_one_is_stale(self):
        refund = self.approved()
        self.assertEqual(self.deliver(self.settled(refund, version=3)), "applied")
        self.assertEqual(self.deliver(self.failed(refund, version=2)), "stale")
        refund.refresh_from_db()
        self.assertEqual(refund.state, "refunded")


class CancellationTests(RefundTestCase):
    def cancel(self):
        data = {"organizer_id": self.org, "event_id": self.event, "version": Event.objects.get(pk=self.event).version,
                "reason_code": "venue_unavailable"}
        return self.call("event_cancel", data, actor=self.owner,
                         step_up=proof("p2_post_organizers_id_events_event_cancel", self.event, data))

    def test_cancellation_revokes_tickets_and_refunds_every_paid_order_in_full_once(self):
        pending_id = self.ask(self.tickets[:1])[1]["id"]  # under review: superseded by the full refund
        status, body = self.cancel()
        self.assertEqual((status, body["state"]), (202, "cancelled"))
        full = RefundRequest.objects.get(kind="event_cancellation")
        self.assertEqual((full.state, full.include_fee, full.amount_minor, full.requested_by_account_id),
                         ("approved", True, self.order_row.total_minor, self.owner))
        self.assertEqual(full.items.count(), 3)
        self.assertEqual(RefundRequest.objects.get(pk=pending_id).state, "rejected")
        self.assertEqual({t.state for t in Ticket.objects.filter(order_id=self.paid["id"])}, {"revoked"})
        event = Event.objects.get(pk=self.event)
        self.assertEqual(refunds.refund_cancelled_event(event, self.owner, timezone.now()), 0)  # idempotent
        self.assertEqual(RefundRequest.objects.filter(kind="event_cancellation").count(), 1)
        self.assertEqual(self.deliver(self.settled(full)), "applied")
        self.assertEqual(Order.objects.get(pk=self.paid["id"]).state, "refunded")
        self.assertEqual({t.state for t in Ticket.objects.filter(order_id=self.paid["id"])}, {"refunded"})

    def test_a_refund_already_in_flight_keeps_its_tickets_and_the_fee_is_refunded_once(self):
        self.terms()
        self.ask(self.tickets[:1])  # approved by rule, the ticket's price only
        partial = RefundRequest.objects.get()
        self.assertEqual(self.cancel()[0], 202)
        full = RefundRequest.objects.get(kind="event_cancellation")
        self.assertEqual(full.amount_minor + partial.amount_minor, self.order_row.total_minor)
        self.assertEqual(full.items.count(), 2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            RefundRequest.objects.create(
                order=full.order, event=full.event, organizer=full.organizer, account_id=full.account_id,
                requested_by_account_id=self.owner, kind="event_cancellation", state="approved",
                reason_code="event_cancelled", currency="USD", amount_minor=1)


class LivePolicyTests(RefundTestCase):
    def test_the_live_policy_keys_carry_the_dec_p2_27_o2_values(self):
        approved = _live_events_policy()["dec_p2_27"]["events_refunds"]
        self.assertEqual(REFUND_KEYS, {
            "refund_until_minimum_hours_before_start": approved["refund_until_minimum_hours_before_start"],
            "refund_second_approver_above_minor": approved["second_approver_above_minor_units"]})
        self.assertEqual(REFUND_KEYS["refund_second_approver_above_minor"], {"USD": 10000, "LRD": 2000000})
        from service import policy
        self.assertEqual(policy.refund_until_minimum(), timedelta(hours=24))
        self.assertEqual((policy.refund_second_approver_above("USD"), policy.refund_second_approver_above("LRD")),
                         (10000, 2000000))


class TermsReadTests(RefundTestCase):
    """Audit BE-20 / MB-07: GET /events/{id}/refund-terms for the buyer, in the shape the app reads (M-155)."""
    APP_SHAPE = {"event_id", "policy", "version", "refund_until"}  # live_events_repository.dart RefundTerms.fromJson

    def read(self, actor=None, event=None, role="viewer"):
        return self.call("event_refund_terms_get", {"event_id": str(event or self.event)}, actor=actor or self.buyer,
                         role=role)

    def test_a_buyer_and_anyone_who_could_buy_read_the_terms_of_a_listed_event(self):
        from service.models import EventListing
        self.assertTrue(EventListing.objects.filter(event_id=self.event).exists())
        self.terms()
        for actor in (self.buyer, uuid4()):
            status, body = self.read(actor)
            self.assertEqual((status, set(body)), (200, self.APP_SHAPE))
            self.assertEqual((body["event_id"], body["policy"], body["version"]), (str(self.event), "refund_until", 1))
            self.assertIsNotNone(body["refund_until"])
        self.assertNotIn(str(self.owner), json.dumps(body))  # who set them is never shown

    def test_no_refund_terms_carry_a_null_deadline(self):
        self.terms(policy="no_refund")
        status, body = self.read()
        self.assertEqual((status, body["policy"], body["refund_until"]), (200, "no_refund", None))

    def test_an_unlisted_event_is_read_only_by_its_buyers_and_anything_else_is_404(self):
        from service.models import EventListing
        self.terms()
        EventListing.objects.filter(event_id=self.event).delete()  # unpublished, suspended or cancelled
        self.assertEqual(self.read()[0], 200)  # the buyer keeps the terms they bought under
        self.assertEqual(self.read(uuid4())[0], 404)
        self.assertEqual(self.read(event=uuid4())[0], 404)

    def test_an_event_without_terms_answers_404_and_privileged_or_anonymous_callers_are_refused(self):
        self.assertEqual(self.read()[0], 404)
        self.terms()
        self.assertEqual(self.read(role="moderator")[0], 403)
        self.assertEqual(self.call("event_refund_terms_get", {"event_id": "nope"}, actor=self.buyer)[0], 400)
        self.assertEqual(self.call("event_refund_terms_get", {"event_id": str(self.event), "x": 1},
                                   actor=self.buyer)[0], 400)

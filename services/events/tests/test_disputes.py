"""Issue 319 slice B: ticket disputes and the DEC-P2-30 P4 / P5 live policy values.

A buyer disputes their own ticket with a P4 dispute reason; staff with a `dispute_review` grant claim and decide it
within the DEC-P2-27 O2 outcomes, citing the P4 policy version. A `refund` outcome never moves money: it opens a
`dispute` refund that a different person approves through the ordinary refund review, and Finance alone settles it.
P5: only staff with `fraud_review` revoke a ticket; an organizer never does.
"""
from datetime import timedelta
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone

from service.models import AuditEvent, Event, RefundRequest, Ticket, TicketDispute

from .support import proof
from .test_refunds import POLICY_VERSION, REFUND_POLICY, RefundTestCase
from .test_tickets_checkin import REVOCATION, _live_events_policy

DECIDE, REVOKE = "p2_post_admin_disputes_id_decision", "p2_post_admin_tickets_id_revoke"
OWN_VIEW = {"id", "subject_type", "subject_id", "state", "reason_code", "outcome", "created_at", "version"}
STAFF_VIEW = {"id", "subject_type", "subject_id", "state", "reason_code", "version", "claimed_by", "created_at",
              "due_at", "outcome"}


class DisputeTestCase(RefundTestCase):
    def setUp(self):
        super().setUp()
        self.adjudicator, self.other_adjudicator = uuid4(), uuid4()
        for account in (self.adjudicator, self.other_adjudicator):
            self.review_grant(account, grant="dispute_review")

    def dispute(self, ticket=None, actor=None, reason="not_admitted", key="auto"):
        ticket = ticket or self.tickets[0]
        return self.call("ticket_dispute_open", {"ticket_id": str(ticket.id), "reason_code": reason},
                         actor=actor or self.buyer, key=key)

    def opened(self, ticket=None, reason="not_admitted"):
        status, body = self.dispute(ticket, reason=reason)
        self.assertEqual(status, 202, body)
        return body["id"]

    def review(self, operation, data, actor=None, attest=True, **kwargs):
        step_up = proof(DECIDE, data["dispute_id"], data) if operation == "dispute_review_decide" and attest else None
        return self.call(operation, data, actor=actor or self.adjudicator, role="moderator", mfa=True,
                         step_up=step_up, **kwargs)

    def claim_dispute(self, dispute_id, actor=None):
        version = TicketDispute.objects.get(pk=dispute_id).version
        return self.review("dispute_review_claim", {"dispute_id": dispute_id, "version": version}, actor)

    def decide_dispute(self, dispute_id, outcome="dismiss", actor=None, attest=True, policy_version=POLICY_VERSION):
        version = TicketDispute.objects.get(pk=dispute_id).version
        data = {"dispute_id": dispute_id, "outcome": outcome, "policy_version": policy_version, "version": version}
        return self.review("dispute_review_decide", data, actor, attest)


class OpenDisputeTests(DisputeTestCase):
    def test_the_buyer_disputes_their_own_ticket_once_with_a_p4_reason(self):
        before = timezone.now()
        status, body = self.dispute(reason="charged_incorrectly")
        self.assertEqual(status, 202, body)
        self.assertEqual(set(body), OWN_VIEW)
        self.assertEqual((body["state"], body["subject_type"], body["subject_id"], body["outcome"], body["version"]),
                         ("open", "ticket", str(self.tickets[0].id), None, 1))
        row = TicketDispute.objects.get()
        self.assertEqual((row.account_id, str(row.order_id), row.reason_code), (self.buyer, self.paid["id"],
                                                                               "charged_incorrectly"))
        # O2: a 14-day target from the policy file.
        self.assertTrue(before + timedelta(days=14) <= row.due_at <= timezone.now() + timedelta(days=14))
        status, body = self.dispute(reason="other")
        self.assertEqual((status, body["code"]), (409, "dispute_exists"))
        self.assertEqual(self.dispute(self.tickets[1], reason="not_as_described")[0], 202)  # another ticket
        self.assertEqual(AuditEvent.objects.filter(kind="events.dispute_opened").count(), 2)

    def test_unknown_codes_and_other_peoples_tickets_are_refused(self):
        for reason in ("cannot_attend", "fraud_suspected", "not_a_code", "Not-Admitted"):
            with self.subTest(reason=reason):
                self.assertEqual(self.dispute(reason=reason)[1]["code"], "invalid_request")
        for actor in (uuid4(), self.owner, self.manager):
            with self.subTest(actor=actor):
                self.assertEqual(self.dispute(actor=actor)[1], {"detail": "Not found", "code": "not_found"})
        status, body = self.call("ticket_dispute_open", {"ticket_id": str(self.tickets[0].id),
                                                         "reason_code": "other", "details": "free text"},
                                 actor=self.buyer)
        self.assertEqual((status, body["code"]), (400, "invalid_request"))  # no free text is taken
        status, body = self.dispute(key=None)
        self.assertEqual((status, body["code"]), (400, "idempotency_key_required"))
        self.assertFalse(TicketDispute.objects.exists())

    def test_the_access_export_carries_the_buyers_disputes_as_ids_and_codes(self):
        import json
        from django.db import connection
        from service import privacy
        dispute_id = self.opened(reason="other")
        self.assertTrue(privacy.export(str(uuid4()), {"request_id": str(uuid4()), "account_id": str(self.buyer),
                                                      "service": "events"}))
        with connection.cursor() as cursor:
            cursor.execute("SELECT payload FROM event_outbox WHERE event_type=%s",
                           ["kolovibe.events.privacy.export_delivered.v1"])
            (payload,), = cursor.fetchall()
        rows = json.loads(payload)["data"]["data"]["ticket_disputes"]
        self.assertEqual(rows, [{"id": dispute_id, "ticket_id": str(self.tickets[0].id), "state": "open",
                                 "reason_code": "other", "outcome": ""}])

    def test_an_idempotent_retry_opens_one_dispute(self):
        first = self.dispute(key="dispute-key-0123456789")
        self.assertEqual(self.dispute(key="dispute-key-0123456789"), first)
        self.assertEqual(TicketDispute.objects.count(), 1)

    def test_a_refunded_ticket_cannot_be_disputed(self):
        Ticket.objects.filter(pk=self.tickets[0].pk).update(state="refunded")
        self.assertEqual(self.dispute()[1]["code"], "state_conflict")

    def test_opening_fails_closed_without_the_policy_values(self):
        for missing in ("dispute_reason_codes", "dispute_target_days", "dispute_outcomes"):
            with self.subTest(missing=missing), override_settings(
                    EVENTS_POLICY={k: v for k, v in REFUND_POLICY.items() if k != missing}):
                self.assertEqual(self.dispute()[0], 503)
        with override_settings(EVENTS_POLICY={**REFUND_POLICY, "dispute_outcomes": ["dismiss", "chargeback"]}):
            self.assertEqual(self.dispute()[0], 503)  # an outcome the code cannot carry out
        self.assertFalse(TicketDispute.objects.exists())

    def test_the_database_allows_one_open_dispute_per_ticket_and_never_the_buyer_as_reviewer(self):
        dispute = TicketDispute.objects.get(pk=self.opened())
        with self.assertRaises(IntegrityError), transaction.atomic():
            TicketDispute.objects.create(ticket=dispute.ticket, order=dispute.order, event=dispute.event,
                                         organizer=dispute.organizer, account_id=self.buyer, reason_code="other",
                                         due_at=dispute.due_at)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TicketDispute.objects.filter(pk=dispute.pk).update(claimed_by_account_id=self.buyer)
        with self.assertRaises(IntegrityError), transaction.atomic():  # an outcome needs its decision
            TicketDispute.objects.filter(pk=dispute.pk).update(state="resolved", outcome="refund")


class OwnDisputeListTests(DisputeTestCase):
    """Audit BE-05 (DOC-205 p2_get_ticket_disputes): the buyer lists their own disputes and nobody else's."""

    def mine(self, actor=None, **data):
        return self.call("ticket_dispute_list", data, actor=actor or self.buyer)

    def test_the_buyer_lists_only_their_own_disputes_as_own_case_views_in_cursor_pages(self):
        first, second = self.opened(self.tickets[0]), self.opened(self.tickets[1], reason="other")
        status, body = self.mine()
        self.assertEqual((status, set(body)), (200, {"items", "next_cursor"}))
        self.assertEqual({item["id"] for item in body["items"]}, {first, second})
        for item in body["items"]:
            self.assertEqual(set(item), OWN_VIEW)
        self.assertNotIn(str(self.adjudicator), str(body))
        status, page = self.mine(limit="1")
        self.assertEqual((status, len(page["items"])), (200, 1))
        status, rest = self.mine(limit=1, cursor=page["next_cursor"])
        self.assertEqual(({page["items"][0]["id"], rest["items"][0]["id"]}, rest["next_cursor"]),
                         ({first, second}, None))
        self.assertEqual(self.mine(uuid4())[1], {"items": [], "next_cursor": None})

    def test_a_decided_dispute_shows_its_outcome_and_bad_input_or_staff_are_refused(self):
        dispute = self.opened()
        self.claim_dispute(dispute)
        self.assertEqual(self.decide_dispute(dispute)[0], 202)
        item = self.mine()[1]["items"][0]
        self.assertEqual((item["state"], item["outcome"]), ("dismissed", "dismiss"))
        self.assertEqual(self.mine(limit="0")[0], 400)
        self.assertEqual(self.mine(cursor="nope")[0], 400)
        self.assertEqual(self.mine(ticket_id=str(self.tickets[0].id))[0], 400)
        self.assertEqual(self.call("ticket_dispute_list", {}, actor=self.adjudicator, role="moderator",
                                   mfa=True)[0], 403)


class ReviewDisputeTests(DisputeTestCase):
    def test_a_granted_reviewer_claims_and_dismisses_with_step_up_and_the_policy_version(self):
        dispute_id = self.opened()
        status, body = self.review("dispute_review_queue", {})
        self.assertEqual((status, [d["id"] for d in body["items"]]), (200, [dispute_id]))
        self.assertEqual(set(body["items"][0]), STAFF_VIEW)
        self.assertEqual(self.review("dispute_review_queue", {"assignment": "me"})[1]["items"], [])
        self.assertEqual(self.decide_dispute(dispute_id)[1]["code"], "claim_required")
        status, body = self.claim_dispute(dispute_id)
        self.assertEqual((status, body["state"], body["claimed_by"]), (202, "investigating", str(self.adjudicator)))
        self.assertEqual(self.claim_dispute(dispute_id, actor=self.other_adjudicator)[1]["code"], "state_conflict")
        self.assertEqual(len(self.review("dispute_review_queue", {"assignment": "me"})[1]["items"]), 1)
        self.assertEqual(self.review("dispute_review_queue", {"assignment": "unclaimed"})[1]["items"], [])
        self.assertEqual(self.decide_dispute(dispute_id, attest=False)[1]["code"], "step_up_required")
        self.assertEqual(self.decide_dispute(dispute_id, policy_version="events_refunds_2026_11")[1]["code"],
                         "policy_version_mismatch")
        self.assertEqual(self.decide_dispute(dispute_id, outcome="approve")[1]["code"], "invalid_request")
        self.assertEqual(self.decide_dispute(dispute_id, actor=self.other_adjudicator)[1]["code"], "claim_required")
        status, body = self.decide_dispute(dispute_id)
        self.assertEqual((status, body["state"], body["outcome"]), (202, "dismissed", "dismiss"))
        row = TicketDispute.objects.get(pk=dispute_id)
        self.assertEqual((row.decided_by_account_id, row.policy_version), (self.adjudicator, "events_refunds_2026_12"))
        self.assertEqual(self.decide_dispute(dispute_id)[1]["code"], "claim_required")  # decided once
        self.assertEqual(Ticket.objects.get(pk=self.tickets[0].pk).state, "issued")
        for kind in ("dispute_queue_read", "dispute_claimed", "dispute_decided"):
            self.assertTrue(AuditEvent.objects.filter(kind=f"events.{kind}").exists(), kind)

    def test_an_outcome_the_policy_does_not_name_is_refused(self):
        dispute_id = self.opened()
        self.claim_dispute(dispute_id)
        with override_settings(EVENTS_POLICY={**REFUND_POLICY, "dispute_outcomes": ["dismiss"]}):
            self.assertEqual(self.decide_dispute(dispute_id, outcome="refund")[1]["code"], "invalid_request")
        self.assertEqual(TicketDispute.objects.get(pk=dispute_id).state, "investigating")

    def test_the_buyer_members_ungranted_and_out_of_scope_staff_see_nothing(self):
        dispute_id = self.opened()
        self.review_grant(self.buyer, grant="dispute_review")
        self.review_grant(self.owner, grant="dispute_review")
        scoped_elsewhere, refund_only, fraud_only = uuid4(), uuid4(), uuid4()
        self.review_grant(scoped_elsewhere, scope=uuid4(), grant="dispute_review")
        self.review_grant(fraud_only, grant="fraud_review")
        for actor in (self.buyer, self.owner, scoped_elsewhere):
            with self.subTest(actor=actor):
                self.assertEqual(self.review("dispute_review_case", {"dispute_id": dispute_id}, actor)[0], 404)
                self.assertEqual(self.claim_dispute(dispute_id, actor=actor)[0], 404)
        for actor in (self.reviewer, refund_only, fraud_only):  # refund_review alone is not dispute_review
            self.assertEqual(self.review("dispute_review_queue", {}, actor)[0], 403)
        self.assertEqual(self.review("dispute_review_queue", {}, self.buyer)[1]["items"], [])
        self.assertEqual(self.review("dispute_review_queue", {}, self.owner)[1]["items"], [])
        self.assertEqual(self.call("dispute_review_case", {"dispute_id": dispute_id}, actor=self.adjudicator,
                                   role="moderator", mfa=False)[0], 403)
        self.assertEqual(self.review("dispute_review_case", {"dispute_id": dispute_id})[0], 200)
        self.assertTrue(AuditEvent.objects.filter(kind="events.dispute_case_read").exists())

    def test_a_refund_outcome_opens_a_dispute_refund_that_someone_else_approves(self):
        ticket = self.tickets[0]
        Ticket.objects.filter(pk=ticket.pk).update(state="admitted", admitted_at=timezone.now(),
                                                   admitted_by_account_id=self.owner)
        dispute_id = self.opened(ticket, reason="not_as_described")
        self.claim_dispute(dispute_id)
        status, body = self.decide_dispute(dispute_id, outcome="refund")
        self.assertEqual((status, body["state"], body["outcome"]), (202, "resolved", "refund"))
        refund = RefundRequest.objects.get()
        self.assertEqual(TicketDispute.objects.get(pk=dispute_id).refund_id, refund.id)
        self.assertEqual((refund.kind, refund.state, refund.reason_code, refund.requested_by_account_id,
                          refund.include_fee),
                         ("dispute", "under_review", "not_as_described", self.adjudicator, False))
        unit = {line["ticket_type_id"]: line["unit_price_minor"]
                for line in self.order_row.pricing_snapshot["lines"]}[str(ticket.ticket_type_id)]
        self.assertEqual(refund.amount_minor, unit)  # the ticket's price only; the fee is not returned
        self.assertEqual([str(t) for t in refund.items.values_list("ticket_id", flat=True)], [str(ticket.id)])
        # The dispute reviewer cannot approve the money they asked for, even with a refund grant.
        self.review_grant(self.adjudicator)
        self.assertEqual(self.claim(refund.id, actor=self.adjudicator)[0], 404)
        # The ordinary refund review approves it; an admitted ticket is refundable only this way.
        self.assertEqual(self.claim(refund.id)[0], 202)
        status, body = self.decide(refund.id, reason="organizer_exception")
        self.assertEqual((status, body["state"], body["kind"]), (202, "approved", "dispute"))
        self.assertEqual(Ticket.objects.get(pk=ticket.pk).state, "admitted")  # until Finance settles

    def test_a_refund_outcome_respects_open_refunds_and_the_order_state(self):
        self.ask(self.tickets[:1])  # an open buyer refund for this ticket
        dispute_id = self.opened()
        self.claim_dispute(dispute_id)
        self.assertEqual(self.decide_dispute(dispute_id, outcome="refund")[1]["code"], "refund_exists")
        self.assertEqual(TicketDispute.objects.get(pk=dispute_id).state, "investigating")
        self.assertEqual(RefundRequest.objects.count(), 1)

    def test_reinstate_gives_a_revoked_ticket_of_a_live_event_a_new_credential(self):
        ticket = self.tickets[0]
        self.review_grant(fraud := uuid4(), grant="fraud_review")
        data = {"ticket_id": str(ticket.id), "version": 1, "reason_code": "fraud_signal"}
        self.assertEqual(self.call("ticket_revoke", data, actor=fraud, role="moderator", mfa=True,
                                   step_up=proof(REVOKE, ticket.id, data))[0], 202)
        dispute_id = self.opened(ticket)
        self.claim_dispute(dispute_id)
        status, body = self.decide_dispute(dispute_id, outcome="reinstate")
        self.assertEqual((status, body["state"], body["outcome"]), (202, "resolved", "reinstate"))
        ticket.refresh_from_db()
        self.assertEqual((ticket.state, ticket.credential_version), ("issued", 3))
        self.assertFalse(RefundRequest.objects.exists())
        # An issued ticket has nothing to reinstate.
        other = self.opened(self.tickets[1])
        self.claim_dispute(other)
        self.assertEqual(self.decide_dispute(other, outcome="reinstate")[1]["code"], "state_conflict")

    def test_reinstate_never_revives_a_ticket_of_a_cancelled_event(self):
        dispute_id = self.opened()
        self.claim_dispute(dispute_id)
        Event.objects.filter(pk=self.event).update(state="cancelled")
        Ticket.objects.filter(pk=self.tickets[0].pk).update(state="revoked")
        self.assertEqual(self.decide_dispute(dispute_id, outcome="reinstate")[1]["code"], "state_conflict")
        self.assertEqual(Ticket.objects.get(pk=self.tickets[0].pk).state, "revoked")


class RefundVocabularyTests(DisputeTestCase):
    def test_refund_requests_and_reviews_accept_only_the_p4_codes(self):
        for reason in ("cannot_attend", "event_changed", "duplicate_purchase", "other"):
            self.assertIn(reason, REFUND_POLICY["refund_request_reason_codes"])
        status, body = self.ask(self.tickets[:1], reason="bought_by_mistake")
        self.assertEqual((status, body["code"]), (400, "invalid_request"))
        refund_id = self.ask(self.tickets[:1], reason="duplicate_purchase")[1]["id"]
        self.claim(refund_id)
        for reason in ("terms_allow", "not_admitted", "dismiss"):
            with self.subTest(reason=reason):
                self.assertEqual(self.decide(refund_id, reason=reason)[1]["code"], "invalid_request")
        status, body = self.decide(refund_id, outcome="reject", reason="outside_terms")
        self.assertEqual((status, body["state"]), (202, "rejected"))
        self.assertEqual(RefundRequest.objects.get(pk=refund_id).decision_reason_code, "outside_terms")


class TicketRevocationPolicyTests(DisputeTestCase):
    def revoke(self, actor, role="moderator", mfa=True):
        ticket = self.tickets[0]
        data = {"ticket_id": str(ticket.id), "version": Ticket.objects.get(pk=ticket.pk).version,
                "reason_code": "fraud_signal"}
        return self.call("ticket_revoke", data, actor=actor, role=role, mfa=mfa,
                         step_up=proof(REVOKE, ticket.id, data))

    def test_organizers_never_revoke_and_only_fraud_review_staff_do(self):
        for actor in (self.owner, self.manager):  # an organizer has no revocation route at all
            for role in ("viewer", "creator"):
                with self.subTest(actor=actor, role=role):
                    self.assertEqual(self.revoke(actor, role=role, mfa=True)[0], 403)
        for actor in (self.adjudicator, self.reviewer):  # dispute_review and refund_review are not enough
            self.assertEqual(self.revoke(actor)[0], 404)
        self.review_grant(fraud := uuid4(), grant="fraud_review")
        self.assertEqual(self.revoke(fraud)[0], 202)

    def test_a_policy_that_lets_organizers_revoke_or_names_another_grant_fails_closed(self):
        self.review_grant(fraud := uuid4(), grant="fraud_review")
        for change in ({"organizer_single_ticket_revocation": True},
                       {"organizer_single_ticket_revocation": "false"},
                       {"ticket_revocation_staff_grant": "dispute_review"},
                       {"ticket_revocation_staff_grant": None}):
            with self.subTest(change=change), override_settings(EVENTS_POLICY={**REFUND_POLICY, **change}):
                self.assertEqual(self.revoke(fraud)[0], 503)
        for missing in REVOCATION:
            with self.subTest(missing=missing), override_settings(
                    EVENTS_POLICY={k: v for k, v in REFUND_POLICY.items() if k != missing}):
                self.assertEqual(self.revoke(fraud)[0], 503)
        self.assertEqual(Ticket.objects.get(pk=self.tickets[0].pk).state, "issued")


class LiveP4P5PolicyTests(DisputeTestCase):
    def test_the_live_policy_keys_carry_the_dec_p2_30_p4_p5_and_dec_p2_27_o2_values(self):
        document = _live_events_policy()
        live, p4, p5 = document["events"], document["dec_p2_30"]["events_refunds"], \
            document["dec_p2_30"]["events_ticket_revocation"]
        o2 = document["dec_p2_27"]["events_refunds"]
        self.assertEqual(live["events_refunds_policy_version"], p4["policy_version"])
        for name in ("refund_request_reason_codes", "refund_review_outcome_codes", "dispute_reason_codes"):
            self.assertEqual(live[name], p4[name], name)
        self.assertEqual((live["dispute_outcomes"], live["dispute_target_days"]),
                         (o2["dispute_outcomes"], o2["dispute_target_days"]))
        self.assertEqual((live["organizer_single_ticket_revocation"], live["ticket_revocation_staff_grant"]),
                         (p5["organizer_single_ticket_revocation"], p5["staff_revocation_grant"]))
        self.assertEqual(live["events_refunds_policy_version"], "events_refunds_2026_12")
        self.assertEqual(live["dispute_reason_codes"], ["not_admitted", "not_as_described", "charged_incorrectly",
                                                        "other"])
        self.assertEqual(live["refund_review_outcome_codes"], ["within_terms", "organizer_exception",
                                                               "outside_terms", "fraud_suspected"])
        self.assertEqual((live["organizer_single_ticket_revocation"], live["ticket_revocation_staff_grant"]),
                         (False, "fraud_review"))
        from service import policy
        self.assertEqual(policy.dispute_outcomes(), {"dismiss", "refund", "reinstate"})
        self.assertEqual(policy.dispute_target(), timedelta(days=14))
        self.assertEqual(policy.ticket_revocation_grant(), "fraud_review")

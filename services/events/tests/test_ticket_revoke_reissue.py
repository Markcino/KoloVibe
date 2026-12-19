"""Issue 320: buyer credential reissue and staff ticket revocation (EV-R-074; DEC-P2-27 O3).

A reissue raises the ticket's credential version, so every earlier credential is `invalid` at the next scan. A
revocation is staff-only (MFA, step-up, a `fraud_review` grant over the organizer, never a member of it) and the next
scan answers `revoked`. Every refusal discloses nothing: an unentitled caller gets the same 404 as an unknown id.
"""
from uuid import uuid4

from django.utils import timezone

from service.models import AuditEvent, EventsGrant, Ticket, TicketRevocation

from .support import proof
from .test_tickets_checkin import CheckinTestCase

PURPOSE = "p2_post_admin_tickets_id_revoke"


class CredentialReissueTests(CheckinTestCase):
    def reissue(self, ticket, actor=None, version=None, key="auto"):
        ticket.refresh_from_db()
        return self.call("ticket_credential_reissue", {"ticket_id": str(ticket.id),
                                                       "version": version or ticket.version},
                         actor=actor or self.buyer, key=key)

    def test_a_reissue_invalidates_every_earlier_credential(self):
        self.happening()
        ticket = self.tickets[0]
        old = self.credential(ticket)
        status, body = self.reissue(ticket)
        self.assertEqual(status, 202, body)
        self.assertNotIn("credential", body)  # the answer is the ticket: nothing secret is stored for a replay
        self.assertEqual((body["id"], body["state"], body["version"]), (str(ticket.id), "issued", 2))
        ticket.refresh_from_db()
        self.assertEqual(ticket.credential_version, 2)
        new = self.credential(ticket)
        self.assertNotEqual(new, old)
        self.assertEqual(new.split(".")[3], "2")
        self.assertEqual(self.scan(old)[1], {"result": "invalid"})
        self.assertEqual(self.scan(new)[1]["result"], "admitted")
        self.assertEqual(AuditEvent.objects.filter(kind="events.ticket_credential_reissued").count(), 1)

    def test_an_idempotent_retry_does_not_raise_the_version_twice(self):
        ticket = self.tickets[0]
        first = self.reissue(ticket, key="reissue-key-0123456789", version=1)
        self.assertEqual(self.reissue(ticket, key="reissue-key-0123456789", version=1), first)
        ticket.refresh_from_db()
        self.assertEqual((ticket.credential_version, ticket.version), (2, 2))
        status, body = self.reissue(ticket, key="reissue-key-0123456789", version=2)
        self.assertEqual((status, body["code"]), (409, "idempotency_conflict"))

    def test_only_the_buyer_may_reissue_and_only_an_issued_ticket_with_the_current_version(self):
        ticket = self.tickets[0]
        for actor in (uuid4(), self.owner, self.manager):
            with self.subTest(actor=actor):
                status, body = self.reissue(ticket, actor=actor)
                self.assertEqual((status, body["code"]), (404, "not_found"))
        status, body = self.reissue(ticket, version=5)
        self.assertEqual((status, body["code"]), (409, "stale_version"))
        for state in ("admitted", "revoked", "refunded"):
            with self.subTest(state=state):
                admitted = state == "admitted"
                Ticket.objects.filter(pk=ticket.pk).update(state=state,
                                                           admitted_at=timezone.now() if admitted else None,
                                                           admitted_by_account_id=self.owner if admitted else None)
                status, body = self.reissue(ticket)
                self.assertEqual((status, body["code"]), (409, "ticket_not_valid"))
        Ticket.objects.filter(pk=ticket.pk).update(state="issued", admitted_at=None, admitted_by_account_id=None)
        from service.models import Order
        Order.objects.filter(pk=self.paid["id"]).update(state="exception")
        status, body = self.reissue(ticket)
        self.assertEqual((status, body["code"]), (409, "ticket_not_valid"))
        ticket.refresh_from_db()
        self.assertEqual(ticket.credential_version, 1)
        status, body = self.call("ticket_credential_reissue", {"ticket_id": str(ticket.id)}, actor=self.buyer)
        self.assertEqual((status, body["code"]), (400, "invalid_request"))  # the version precondition is required


class TicketRevocationTests(CheckinTestCase):
    def setUp(self):
        super().setUp()
        self.reviewer = uuid4()
        EventsGrant.objects.create(account_id=self.reviewer, grant="fraud_review", reason_code="pilot_cohort",
                                   requested_by_account_id=uuid4(), approved_by_account_id=uuid4())

    def revoke(self, ticket, actor=None, attest=True, role="moderator", mfa=True, reason="fraud_signal", key="auto",
               version=None):
        ticket.refresh_from_db()
        data = {"ticket_id": str(ticket.id), "version": version or ticket.version, "reason_code": reason}
        step_up = proof(PURPOSE, ticket.id, data) if attest else None
        return self.call("ticket_revoke", data, actor=actor or self.reviewer, role=role, mfa=mfa, step_up=step_up,
                         key=key)

    def test_a_revoked_ticket_never_admits_and_shows_no_credential(self):
        self.happening()
        ticket = self.tickets[0]
        credential = self.credential(ticket)
        status, body = self.revoke(ticket)
        self.assertEqual(status, 202, body)
        self.assertEqual((body["state"], body["admission_state"]), ("revoked", "revoked"))
        self.assertEqual(self.scan(credential)[1], {"result": "invalid"})  # the credential version moved on
        ticket.refresh_from_db()
        self.assertEqual(ticket.credential_version, 2)
        status, body = self.call("ticket_credential", {"ticket_id": str(ticket.id)}, actor=self.buyer)
        self.assertEqual((status, body["code"]), (409, "ticket_not_valid"))
        revocation = TicketRevocation.objects.get()
        self.assertEqual((revocation.ticket_id, revocation.actor_account_id, revocation.reason_code),
                         (ticket.id, self.reviewer, "fraud_signal"))
        self.assertEqual(AuditEvent.objects.filter(kind="events.ticket_revoked").count(), 1)
        status, body = self.revoke(ticket)
        self.assertEqual((status, body["code"]), (409, "state_conflict"))
        self.assertEqual(TicketRevocation.objects.count(), 1)

    def test_revocation_needs_mfa_step_up_a_reason_and_the_current_version(self):
        ticket = self.tickets[0]
        self.assertEqual(self.revoke(ticket, mfa=False)[0], 403)
        self.assertEqual(self.revoke(ticket, role="viewer")[0], 403)
        status, body = self.revoke(ticket, attest=False)
        self.assertEqual((status, body["code"]), (403, "step_up_required"))
        data = {"ticket_id": str(ticket.id), "version": 1, "reason_code": "fraud_signal"}
        other = proof(PURPOSE, self.tickets[1].id, {**data, "ticket_id": str(self.tickets[1].id)})
        status, body = self.call("ticket_revoke", data, actor=self.reviewer, role="moderator", mfa=True,
                                 step_up=other)  # a proof for another ticket authorizes nothing here
        self.assertEqual((status, body["code"]), (403, "step_up_required"))
        status, body = self.revoke(ticket, reason="not_in_vocabulary")
        self.assertEqual((status, body["code"]), (400, "invalid_request"))
        status, body = self.revoke(ticket, version=7)
        self.assertEqual((status, body["code"]), (409, "stale_version"))
        Ticket.objects.filter(pk=ticket.pk).update(state="admitted", admitted_at=timezone.now(),
                                                   admitted_by_account_id=self.owner)
        status, body = self.revoke(ticket)
        self.assertEqual((status, body["code"]), (409, "state_conflict"))
        self.assertFalse(TicketRevocation.objects.exists())

    def test_only_an_unconflicted_fraud_reviewer_for_the_organizer_may_revoke(self):
        ticket = self.tickets[0]
        scoped_elsewhere, no_grant, wrong_grant, revoked_grant = uuid4(), uuid4(), uuid4(), uuid4()
        EventsGrant.objects.create(account_id=scoped_elsewhere, grant="fraud_review", scope_id=uuid4(),
                                   reason_code="pilot_cohort", requested_by_account_id=uuid4(),
                                   approved_by_account_id=uuid4())
        EventsGrant.objects.create(account_id=wrong_grant, grant="refund_review", reason_code="pilot_cohort",
                                   requested_by_account_id=uuid4(), approved_by_account_id=uuid4())
        EventsGrant.objects.create(account_id=revoked_grant, grant="fraud_review", state="revoked",
                                   reason_code="pilot_cohort", requested_by_account_id=uuid4(),
                                   approved_by_account_id=uuid4())
        member_reviewer, _ = self.add_member(self.owner, self.org, "checkin")
        EventsGrant.objects.create(account_id=member_reviewer, grant="fraud_review", reason_code="pilot_cohort",
                                   requested_by_account_id=uuid4(), approved_by_account_id=uuid4())
        for actor in (scoped_elsewhere, no_grant, wrong_grant, revoked_grant, member_reviewer):
            with self.subTest(actor=actor):
                status, body = self.revoke(ticket, actor=actor)
                self.assertEqual((status, body), (404, {"detail": "Not found", "code": "not_found"}))
        unknown = Ticket(id=uuid4(), event_id=ticket.event_id, credential_version=1, version=1)
        data = {"ticket_id": str(unknown.id), "version": 1, "reason_code": "fraud_signal"}
        status, body = self.call("ticket_revoke", data, actor=self.reviewer, role="moderator", mfa=True,
                                 step_up=proof(PURPOSE, unknown.id, data))
        self.assertEqual((status, body["code"]), (404, "not_found"))  # identical to a denial
        self.assertEqual(Ticket.objects.get(pk=ticket.pk).state, "issued")
        self.assertEqual(self.revoke(ticket, role="administrator")[0], 202)

    def test_staff_read_gives_the_version_a_revocation_names_and_only_to_an_entitled_reviewer(self):
        ticket = self.tickets[0]
        read = {"ticket_id": str(ticket.id)}
        status, body = self.call("ticket_staff_get", read, actor=self.reviewer, role="moderator", mfa=True)
        self.assertEqual(status, 200, body)
        self.assertEqual((body["id"], body["state"], body["version"]), (str(ticket.id), "issued", 1))
        self.assertFalse({"account_id", "credential", "credential_version"} & set(body))  # no buyer, no secret
        self.assertEqual(AuditEvent.objects.filter(kind="events.ticket_case_read").count(), 1)
        self.assertEqual(self.revoke(ticket, version=body["version"])[0], 202)
        status, body = self.call("ticket_staff_get", read, actor=self.reviewer, role="administrator", mfa=True)
        self.assertEqual((status, body["state"], body["version"]), (200, "revoked", 2))
        self.assertEqual(self.call("ticket_staff_get", read, actor=self.reviewer, role="moderator", mfa=False)[0], 403)
        self.assertEqual(self.call("ticket_staff_get", read, actor=self.buyer)[0], 403)
        member_reviewer, _ = self.add_member(self.owner, self.org, "checkin")
        wrong_grant = uuid4()
        EventsGrant.objects.create(account_id=member_reviewer, grant="fraud_review", reason_code="pilot_cohort",
                                   requested_by_account_id=uuid4(), approved_by_account_id=uuid4())
        EventsGrant.objects.create(account_id=wrong_grant, grant="refund_review", reason_code="pilot_cohort",
                                   requested_by_account_id=uuid4(), approved_by_account_id=uuid4())
        for actor in (uuid4(), wrong_grant, member_reviewer):
            with self.subTest(actor=actor):
                status, body = self.call("ticket_staff_get", read, actor=actor, role="moderator", mfa=True)
                self.assertEqual((status, body), (404, {"detail": "Not found", "code": "not_found"}))
        status, body = self.call("ticket_staff_get", {"ticket_id": str(uuid4())}, actor=self.reviewer,
                                 role="moderator", mfa=True)
        self.assertEqual((status, body["code"]), (404, "not_found"))  # identical to a denial

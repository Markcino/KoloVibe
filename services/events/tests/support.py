"""Shared test helpers: call the dispatcher exactly as the Gateway's signed envelope would."""
import json
from uuid import uuid4

from django.test import RequestFactory, TestCase, override_settings

from service.api import dispatch
from service.models import EventsGrant
from service.step_up import action_digest

POLICY = {"max_open_organizers_per_account": 3, "max_active_members_per_organizer": 4,
          "max_pending_invitations_per_organizer": 3, "invitation_ttl_hours": 72,
          "max_verification_submissions": 2, "verification_evidence_kinds": ["contact_channel", "declaration"],
          "verification_reason_codes": ["evidence_sufficient", "evidence_insufficient", "contact_unconfirmed"],
          "verification_policy_version": "evt_verification_v1",
          "enforcement_reason_codes": ["fraud_signal", "policy_breach", "appeal_upheld"],
          "counties": ["montserrado", "margibi", "bong"], "event_timezones": ["Africa/Monrovia"],
          "max_event_length_hours": 72, "event_review_reason_codes": ["content_acceptable", "details_incomplete"],
          "event_review_policy_version": "evt_review_v1",
          "event_cancellation_reason_codes": ["venue_unavailable", "organizer_decision"],
          "ticket_currencies": [{"code": "USD", "exponent": 2}, {"code": "LRD", "exponent": 2}],
          "reservation_hold_minutes": 10, "max_tickets_per_order": 6, "max_tickets_per_account_per_event": 10,
          # Test data only: DR-EV-21 (fees) and DR-EV-25 (refunds) have no owner values yet.
          "ticket_fee_policy": {"id": "5f0c6d1e-0000-4000-8000-00000000fee1", "percent_bps": 500,
                                "fixed_minor": {"USD": 25, "LRD": 0}, "bearer": "buyer", "rounding": "half_up"},
          "ticket_refund_policy_id": "5f0c6d1e-0000-4000-8000-0000000a0ef1",
          "order_cancellation_reason_codes": ["changed_mind", "duplicate_order"]}


def proof(operation_id, resource_id, command):
    """The attestation the Gateway sends after Identity accepted a step-up proof for exactly this command."""
    return {"purpose": operation_id, "resource_id": None if resource_id is None else str(resource_id),
            "action_digest": action_digest(operation_id, command)}


@override_settings(EVENTS_POLICY=POLICY)
class EventsTestCase(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.n = 0

    def call(self, operation, data=None, *, actor=None, role="viewer", mfa=False, verified=True, key="auto",
             caller="gateway", envelope=None, step_up=None):
        self.n += 1
        if key == "auto":
            key = f"idem-key-{self.n:016d}"
        body = envelope if envelope is not None else {
            "actor_id": str(actor or uuid4()), "role": role, "mfa_verified": mfa, "email_verified": verified,
            "idempotency_key": key, "origin": None, "data": data or {}, "step_up": step_up}
        request = self.factory.post(f"/internal/events/{operation}", json.dumps(body), content_type="application/json")
        request.service_caller = caller
        response = dispatch(request, operation)
        return response.status_code, (json.loads(response.content) if response.content else None)

    def entitle(self, account):
        EventsGrant.objects.create(account_id=account, grant="organizer_registration", reason_code="pilot_cohort",
                                   requested_by_account_id=uuid4(), approved_by_account_id=uuid4())

    def register(self, account=None, name="Monrovia Live"):
        account = account or uuid4()
        if not EventsGrant.objects.filter(account_id=account, grant="organizer_registration").exists():
            self.entitle(account)
        status, body = self.call("organizer_register", {"display_name": name}, actor=account)
        assert status == 202, (status, body)
        return account, body

    def add_member(self, owner, organizer_id, role="manager", account=None):
        account = account or uuid4()
        status, body = self.call("invitation_create", {"organizer_id": organizer_id, "role": role}, actor=owner)
        assert status == 202, (status, body)
        status, member = self.call("invitation_redeem", {"code": body["code"]}, actor=account)
        assert status == 202, (status, member)
        return account, member

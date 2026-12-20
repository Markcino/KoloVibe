"""Registry-driven authorization: every operation is declared here, and the declarations are enforced (AC-EV-002)."""
import json
from uuid import uuid4

from django.test import RequestFactory, SimpleTestCase

from service.api import OPERATIONS, dispatch

from .support import EventsTestCase

PUBLIC = ("anonymous", "viewer", "creator", "moderator", "administrator")
# operation -> (identity roles, MFA, organizer member roles or None, step-up purpose or None)
MATRIX = {
    "organizer_register": (("viewer", "creator"), False, None, None),
    "organizer_list_mine": (("viewer", "creator"), False, None, None),
    "organizer_get": (("viewer", "creator"), False, ("owner", "manager"), None),
    "organizer_update": (("viewer", "creator"), False, ("owner", "manager"), None),
    "organizer_dashboard": (("viewer", "creator"), False, ("owner", "manager"), None),
    "member_list": (("viewer", "creator"), False, ("owner", "manager"), None),
    "invitation_create": (("viewer", "creator"), False, ("owner",), None),
    "invitation_revoke": (("viewer", "creator"), False, ("owner",), None),
    "invitation_redeem": (("viewer", "creator"), False, None, None),
    "member_update": (("viewer", "creator"), False, ("owner",), "p2_patch_organizers_id_members_member"),
    "member_remove": (("viewer", "creator"), False, ("owner",), "p2_delete_organizers_id_members_member"),
    "organizer_close": (("viewer", "creator"), False, ("owner",), "p2_post_organizers_id_close"),
    "grant_list": (("administrator",), True, None, "p2_get_admin_event_grants"),
    "grant_create": (("administrator",), True, None, "p2_post_admin_event_grants"),
    "grant_revoke": (("administrator",), True, None, "p2_delete_admin_event_grants_id"),
    "verification_get": (("viewer", "creator"), False, ("owner", "manager"), None),
    "verification_submit": (("viewer", "creator"), False, ("owner",), None),
    "verification_respond": (("viewer", "creator"), False, ("owner",), None),
    "review_queue": (("moderator", "administrator"), True, None, None),
    "review_case": (("moderator", "administrator"), True, None, None),
    "review_claim": (("moderator", "administrator"), True, None, None),
    "review_decide": (("moderator", "administrator"), True, None, None),
    "organizer_restrict": (("moderator", "administrator"), True, None, "p2_post_admin_organizers_id_restrict"),
    "organizer_suspend": (("moderator", "administrator"), True, None, "p2_post_admin_organizers_id_suspend"),
    "organizer_restore": (("moderator", "administrator"), True, None, "p2_post_admin_organizers_id_restore"),
    "venue_list": (("viewer", "creator"), False, ("owner", "manager"), None),
    "venue_create": (("viewer", "creator"), False, ("owner", "manager"), None),
    "venue_update": (("viewer", "creator"), False, ("owner", "manager"), None),
    "event_list": (("viewer", "creator"), False, ("owner", "manager"), None),
    "event_create": (("viewer", "creator"), False, ("owner", "manager"), None),
    "event_get": (("viewer", "creator"), False, ("owner", "manager"), None),
    "event_update": (("viewer", "creator"), False, ("owner", "manager"), None),
    "revision_list": (("viewer", "creator"), False, ("owner", "manager"), None),
    "revision_get": (("viewer", "creator"), False, ("owner", "manager"), None),
    "event_submit": (("viewer", "creator"), False, ("owner", "manager"), None),
    "event_withdraw": (("viewer", "creator"), False, ("owner", "manager"), None),
    "event_publish": (("viewer", "creator"), False, ("owner", "manager"), None),
    "event_unpublish": (("viewer", "creator"), False, ("owner", "manager"), None),
    "event_review_queue": (("moderator", "administrator"), True, None, None),
    "event_review_case": (("moderator", "administrator"), True, None, None),
    "event_review_claim": (("moderator", "administrator"), True, None, None),
    "event_review_decide": (("moderator", "administrator"), True, None, None),
    "event_cancel": (("viewer", "creator"), False, ("owner",), "p2_post_organizers_id_events_event_cancel"),
    "event_suspend": (("moderator", "administrator"), True, None, "p2_post_admin_events_id_suspend"),
    "event_restore": (("moderator", "administrator"), True, None, "p2_post_admin_events_id_restore"),
    "event_staff_cancel": (("moderator", "administrator"), True, None, "p2_post_admin_events_id_cancel"),
    "public_event_list": (PUBLIC, False, None, None),
    "public_event_get": (PUBLIC, False, None, None),
    "event_category_list": (PUBLIC, False, None, None),
    "ticket_type_list": (("viewer", "creator"), False, ("owner", "manager"), None),
    "ticket_type_create": (("viewer", "creator"), False, ("owner", "manager"), None),
    "ticket_type_update": (("viewer", "creator"), False, ("owner", "manager"), None),
    "ticket_type_pause": (("viewer", "creator"), False, ("owner", "manager"), None),
    "public_ticket_type_list": (PUBLIC, False, None, None),
    "reservation_create": (("viewer", "creator"), False, None, None),
    "reservation_get": (("viewer", "creator"), False, None, None),
    "reservation_release": (("viewer", "creator"), False, None, None),
    "order_create": (("viewer", "creator"), False, None, None),
    "order_get": (("viewer", "creator"), False, None, None),
    "order_list": (("viewer", "creator"), False, None, None),
    "order_cancel": (("viewer", "creator"), False, None, None),
    "organizer_order_list": (("viewer", "creator"), False, ("owner", "manager"), None),
    "ticket_list": (("viewer", "creator"), False, None, None),
    "ticket_get": (("viewer", "creator"), False, None, None),
    "ticket_credential": (("viewer", "creator"), False, None, None),
    "ticket_credential_reissue": (("viewer", "creator"), False, None, None),
    "ticket_staff_get": (("moderator", "administrator"), True, None, None),
    "ticket_revoke": (("moderator", "administrator"), True, None, "p2_post_admin_tickets_id_revoke"),
    "checkin_staff_assign": (("viewer", "creator"), False, ("owner", "manager"), None),
    "checkin_staff_remove": (("viewer", "creator"), False, ("owner", "manager"), None),
    # Issue 319 (DEC-P2-27 O2): refund terms, buyer refunds and refund review.
    "event_refund_terms_set": (("viewer", "creator"), False, ("owner",), None),
    "refund_request": (("viewer", "creator"), False, None, None),
    "refund_get": (("viewer", "creator"), False, None, None),
    "refund_review_queue": (("moderator", "administrator"), True, None, None),
    "refund_review_case": (("moderator", "administrator"), True, None, None),
    "refund_review_claim": (("moderator", "administrator"), True, None, "p2_post_admin_refunds_id_claim"),
    "refund_review_decide": (("moderator", "administrator"), True, None, "p2_post_admin_refunds_id_decision"),
    # Issue 319 slice B (DR-EV-28; DEC-P2-30 P4): ticket disputes and dispute review.
    "ticket_dispute_open": (("viewer", "creator"), False, None, None),
    "ticket_dispute_list": (("viewer", "creator"), False, None, None),  # audit BE-05: the buyer's own disputes
    "event_refund_terms_get": (("viewer", "creator"), False, None, None),  # audit BE-20 / MB-07
    "dispute_review_queue": (("moderator", "administrator"), True, None, None),
    "dispute_review_case": (("moderator", "administrator"), True, None, None),
    "dispute_review_claim": (("moderator", "administrator"), True, None, None),
    "dispute_review_decide": (("moderator", "administrator"), True, None, "p2_post_admin_disputes_id_decision"),
    # Scanning resolves the organizer from the event: owner, manager, or an assigned checkin member (tickets.py).
    "checkin": (("viewer", "creator"), False, None, None),
    "checkin_summary": (("viewer", "creator"), False, None, None),
    "checkin_assignment_list_mine": (("viewer", "creator"), False, None, None),
}
ROLES = ("viewer", "creator", "moderator", "administrator")


class RegistryTests(SimpleTestCase):
    def test_every_operation_is_declared_and_matches_its_registration(self):
        self.assertEqual(set(OPERATIONS), set(MATRIX))
        for name, (roles, mfa, members, _) in MATRIX.items():
            op = OPERATIONS[name]
            self.assertEqual((set(op.roles), op.mfa, op.member_roles and set(op.member_roles)),
                             (set(roles), mfa, members and set(members)), name)

    def test_every_step_up_purpose_is_named_in_its_handler(self):
        import inspect
        for name, (_, _, _, purpose) in MATRIX.items():
            source = inspect.getsource(OPERATIONS[name].handler)
            self.assertEqual(purpose is not None and purpose in source, purpose is not None, name)

    def test_only_the_gateway_may_call_and_only_by_post(self):
        factory = RequestFactory()
        for caller in (None, "identity", "business"):
            request = factory.post("/internal/events/organizer_list_mine", "{}", content_type="application/json")
            if caller:
                request.service_caller = caller
            self.assertEqual(dispatch(request, "organizer_list_mine").status_code, 403)
        request = factory.get("/internal/events/organizer_list_mine")
        request.service_caller = "gateway"
        self.assertEqual(dispatch(request, "organizer_list_mine").status_code, 405)


NIL = "00000000-0000-0000-0000-000000000000"


class EnforcementTests(EventsTestCase):
    def test_wrong_identity_roles_and_missing_mfa_are_refused_before_any_work(self):
        for name, (roles, mfa, _, _) in MATRIX.items():
            for role in ROLES:
                if role in roles:
                    continue
                with self.subTest(operation=name, role=role):
                    self.assertEqual(self.call(name, {}, role=role, mfa=True)[0], 403)
            if mfa:
                self.assertEqual(self.call(name, {}, role=roles[0], mfa=False)[0], 403, name)

    def test_non_members_and_wrong_member_roles_get_404_before_validation(self):
        owner, organizer = self.register()
        checkin, _ = self.add_member(owner, organizer["id"], "checkin")
        manager, _ = self.add_member(owner, organizer["id"], "manager")
        accounts = {"stranger": uuid4(), "checkin": checkin, "manager": manager}
        for name, (_, _, members, _) in MATRIX.items():
            if members is None:
                continue
            for label, account in accounts.items():
                if label in members:
                    continue
                with self.subTest(operation=name, who=label):
                    # A malformed body is still a 404: authorization is decided before validation.
                    status, body = self.call(name, {"organizer_id": organizer["id"], "junk": True}, actor=account)
                    self.assertEqual((status, body["code"]), (404, "not_found"))

    def test_envelope_tampering_is_refused(self):
        base = {"actor_id": str(uuid4()), "role": "viewer", "mfa_verified": False, "email_verified": True,
                "idempotency_key": None, "origin": None, "data": {}, "step_up": None}
        bad = [{**base, "extra": 1}, {**base, "role": 5}, {**base, "mfa_verified": "true"},
               {**base, "actor_id": "not-a-uuid"}, {**base, "data": []},
               {**base, "step_up": {"purpose": "x", "resource_id": None}},
               {**base, "step_up": {"purpose": "x", "resource_id": None, "action_digest": "ABC"}},
               {**base, "step_up": {"purpose": "x", "resource_id": "nope", "action_digest": "a" * 64}},
               {**base, "role": "anonymous"}, {**base, "actor_id": NIL},
               {**base, "role": "anonymous", "actor_id": NIL, "email_verified": True},
               {**base, "role": "anonymous", "actor_id": NIL, "email_verified": False, "mfa_verified": True}]
        for envelope in bad:
            self.assertEqual(self.call("organizer_list_mine", envelope=envelope)[0], 400, envelope)

    def test_private_answers_are_not_cacheable(self):
        request = RequestFactory().post("/internal/events/organizer_list_mine", json.dumps({
            "actor_id": str(uuid4()), "role": "viewer", "mfa_verified": False, "email_verified": True,
            "idempotency_key": None, "origin": None, "data": {}, "step_up": None}), content_type="application/json")
        request.service_caller = "gateway"
        self.assertIn("no-store", dispatch(request, "organizer_list_mine")["Cache-Control"])

    def test_mutations_need_an_idempotency_key(self):
        account = uuid4()
        self.entitle(account)
        status, body = self.call("organizer_register", {"display_name": "X"}, actor=account, key=None)
        self.assertEqual((status, body["code"]), (400, "idempotency_key_required"))

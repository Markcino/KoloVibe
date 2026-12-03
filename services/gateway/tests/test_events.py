"""Gateway behaviour for Events routes: closed by default; authenticate, bind actor, bound, forward; no rules here."""
import json
from unittest.mock import patch
from uuid import uuid4

from django.http import JsonResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from service.events import OPERATIONS, events_endpoint
from service.routes import events as event_routes
from .test_videos import Response as _Response


class Response(_Response):
    def __init__(self, payload, status=200):
        super().__init__(payload)
        self.status = status

ACTOR = str(uuid4())
KEY = "idem-key-0123456789"


class EventsGatewayTests(SimpleTestCase):
    def call(self, operations, *, method="POST", body=None, query="", headers=None, **ids):
        data = json.dumps(body) if body is not None else ""
        request = RequestFactory().generic(method, "/api/v1/x" + query, data, content_type="application/json",
                                           **(headers or {}))
        return events_endpoint(request, operations, **ids)

    @override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset())
    def test_routes_are_closed_by_default(self):
        self.assertEqual(event_routes.patterns(), [])

    @override_settings(ENVIRONMENT="local", LOCAL_EVENTS_ENABLED=True)
    def test_local_flag_opens_exactly_the_routed_operations(self):
        routed = {name for pattern in event_routes.patterns()
                  for name in pattern.default_args["operations"].values()}
        self.assertEqual(routed, set(OPERATIONS))

    @patch("service.business.signed_internal_request")
    def test_anonymous_request_never_reaches_events(self, peer):
        self.assertEqual(self.call({"GET": "organizer_list_mine"}, method="GET").status_code, 401)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "creator"))
    def test_actor_comes_from_the_session_and_the_path_names_the_organizer(self, actor, peer):
        peer.return_value = Response(json.dumps({"id": "x"}).encode(), status=202)
        organizer = uuid4()
        response = self.call({"POST": "organizer_close"}, body={"version": 1},
                             headers={"HTTP_IDEMPOTENCY_KEY": KEY, "HTTP_X_STEP_UP_TOKEN": "t" * 40},
                             organizer_id=organizer)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(peer.call_args.args[:2], ("events", "/internal/events/organizer_close"))
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual(envelope, {"actor_id": ACTOR, "role": "creator", "mfa_verified": False,
                                    "email_verified": False, "idempotency_key": KEY, "origin": None,
                                    "step_up": None, "data": {"version": 1, "organizer_id": str(organizer)}})

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_registration_and_redemption_demand_a_verified_email(self, actor, peer):
        peer.return_value = Response(b'{"id":"x"}', status=202)
        for operation in ("organizer_register", "invitation_redeem"):
            self.call({"POST": operation}, body={}, headers={"HTTP_IDEMPOTENCY_KEY": KEY})
            self.assertIs(actor.call_args.kwargs["require_verified_email"], True, operation)

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_malformed_requests_are_refused_before_forwarding(self, actor, peer):
        organizer = uuid4()
        cases = [dict(operations={"GET": "organizer_list_mine"}, method="GET", query="?role=admin"),
                 dict(operations={"GET": "organizer_get"}, method="GET", body={"x": 1}, organizer_id=organizer),
                 dict(operations={"POST": "invitation_create"}, body={"organizer_id": str(uuid4()), "role": "manager"},
                      organizer_id=organizer),
                 dict(operations={"POST": "organizer_register"}, body={"a": 1}, headers={"HTTP_IDEMPOTENCY_KEY": "short"})]
        for case in cases:
            self.assertEqual(self.call(**case).status_code, 400, case)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "creator"))
    def test_draft_routes_forward_every_path_id_and_refuse_collisions(self, actor, peer):
        peer.return_value = Response(b'{"id":"x"}')
        organizer, event, revision = uuid4(), uuid4(), uuid4()
        response = self.call({"GET": "revision_get"}, method="GET", organizer_id=organizer, event_id=event,
                             revision_id=revision)
        self.assertEqual(response.status_code, 200)
        self.assertIs(actor.call_args.kwargs["require_verified_email"], False)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual(envelope["data"], {"organizer_id": str(organizer), "event_id": str(event),
                                            "revision_id": str(revision)})
        peer.reset_mock()
        response = self.call({"PATCH": "event_update"}, method="PATCH", body={"event_id": str(uuid4())},
                             headers={"HTTP_IDEMPOTENCY_KEY": KEY}, organizer_id=organizer, event_id=event)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.call({"GET": "event_list"}, method="GET", query="?state=draft",
                                   organizer_id=organizer).status_code, 400)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    @patch("service.events.principal")
    def test_grant_routes_are_for_mfa_administrators_only(self, principal, peer):
        principal.return_value = (ACTOR, "moderator")
        self.assertEqual(self.call({"GET": "grant_list"}, method="GET").status_code, 403)
        principal.return_value = JsonResponse({"detail": "Forbidden"}, status=403)
        self.assertEqual(self.call({"GET": "grant_list"}, method="GET").status_code, 403)
        peer.assert_not_called()
        principal.return_value = (ACTOR, "administrator")
        peer.return_value = Response(b'{"items":[],"next_cursor":null}')
        self.assertEqual(self.call({"GET": "grant_list"}, method="GET").status_code, 200)
        self.assertIs(json.loads(peer.call_args.kwargs["payload"])["mfa_verified"], True)

    @patch("service.business.signed_internal_request")
    @patch("service.events.principal")
    def test_review_and_enforcement_routes_take_mfa_staff_with_a_verified_email(self, principal, peer):
        principal.return_value = JsonResponse({"detail": "Forbidden"}, status=403)
        self.assertEqual(self.call({"GET": "review_queue"}, method="GET").status_code, 403)
        peer.assert_not_called()
        peer.return_value = Response(b'{"items":[],"next_cursor":null}')
        for role in ("moderator", "administrator"):
            principal.return_value = (ACTOR, role)
            response = self.call({"GET": "review_queue"}, method="GET", query="?assignment=me")
            self.assertEqual(response.status_code, 200, role)
            self.assertEqual(principal.call_args.kwargs, {"require_verified_email": True})
            envelope = json.loads(peer.call_args.kwargs["payload"])
            self.assertEqual((envelope["role"], envelope["mfa_verified"], envelope["email_verified"],
                              envelope["step_up"], envelope["data"]), (role, True, True, None, {"assignment": "me"}))
        organizer = str(uuid4())
        peer.return_value = Response(b'{"detail":"Step-up authentication is required","code":"step_up_required"}')
        self.call({"POST": "organizer_suspend"}, body={"version": 1, "reason_code": "policy_breach"},
                  headers={"HTTP_IDEMPOTENCY_KEY": KEY, "HTTP_X_STEP_UP_TOKEN": "client-sent"},
                  organizer_id=organizer)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["step_up"], envelope["data"]["organizer_id"]), (None, organizer))

    @patch("service.business.signed_internal_request")
    @patch("service.events.principal")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "creator"))
    def test_publication_review_is_for_mfa_staff_and_team_commands_for_members(self, actor, principal, peer):
        principal.return_value = JsonResponse({"detail": "Forbidden"}, status=403)
        for operation in ("event_review_queue", "event_review_case"):
            self.assertEqual(self.call({"GET": operation}, method="GET").status_code, 403, operation)
        peer.assert_not_called()
        principal.return_value = (ACTOR, "moderator")
        peer.return_value = Response(b'{"id":"x"}', status=202)
        revision = uuid4()
        self.call({"POST": "event_review_claim"}, body={"version": 1}, headers={"HTTP_IDEMPOTENCY_KEY": KEY},
                  revision_id=revision)
        self.assertEqual(principal.call_args.kwargs, {"require_verified_email": True})
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["data"],
                         {"version": 1, "revision_id": str(revision)})
        organizer, event = uuid4(), uuid4()
        for operation in ("event_submit", "event_withdraw", "event_publish", "event_unpublish"):
            response = self.call({"POST": operation}, body={"version": 3}, headers={"HTTP_IDEMPOTENCY_KEY": KEY},
                                 organizer_id=organizer, event_id=event)
            self.assertEqual(response.status_code, 202, operation)
            self.assertEqual(peer.call_args.args[1], f"/internal/events/{operation}")

    @patch("service.business.signed_internal_request")
    @patch("service.events.principal", return_value=(ACTOR, "moderator"))
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "creator"))
    def test_event_cancel_suspend_and_restore_never_forward_a_client_step_up_token(self, actor, principal, peer):
        peer.return_value = Response(b'{"id":"x"}', status=202)
        event = uuid4()
        body = {"version": 2, "reason_code": "policy_breach"}
        headers = {"HTTP_IDEMPOTENCY_KEY": KEY, "HTTP_X_STEP_UP_TOKEN": "client-sent"}
        for operation in ("event_suspend", "event_restore", "event_staff_cancel"):
            self.assertEqual(self.call({"POST": operation}, body=body, headers=headers, event_id=event).status_code,
                             202, operation)
            self.assertEqual(peer.call_args.args[1], f"/internal/events/{operation}")
            envelope = json.loads(peer.call_args.kwargs["payload"])
            self.assertEqual((envelope["step_up"], envelope["data"]["event_id"]), (None, str(event)))
            self.assertEqual(principal.call_args.kwargs, {"require_verified_email": True})
        self.call({"POST": "event_cancel"}, body=body, headers=headers, organizer_id=uuid4(), event_id=event)
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["step_up"], None)

    @patch("service.business.signed_internal_request")
    @patch("service.business._invoke")
    def test_public_reads_are_anonymous_without_a_credential_and_refuse_a_bad_one(self, invoke, peer):
        peer.return_value = Response(b'{"items":[],"next_cursor":null}')
        response = self.call({"GET": "public_event_list"}, method="GET", query="?q=jazz&county=montserrado")
        self.assertEqual(response.status_code, 200)
        invoke.assert_not_called()
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["actor_id"], envelope["role"], envelope["mfa_verified"], envelope["email_verified"],
                          envelope["step_up"], envelope["data"]),
                         ("00000000-0000-0000-0000-000000000000", "anonymous", False, False, None,
                          {"q": "jazz", "county": "montserrado"}))
        peer.reset_mock()
        response = self.call({"GET": "public_event_get"}, method="GET", headers={"HTTP_AUTHORIZATION": "Basic x"},
                             event_id=uuid4())
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.call({"GET": "public_event_list"}, method="GET", query="?sort=price").status_code, 400)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_reservations_need_a_verified_email_and_carry_only_path_ids(self, actor, peer):
        peer.return_value = Response(b'{"id":"x"}', status=202)
        event = uuid4()
        body = {"items": [{"ticket_type_id": str(uuid4()), "quantity": 2}]}
        response = self.call({"POST": "reservation_create"}, body=body, headers={"HTTP_IDEMPOTENCY_KEY": KEY},
                             event_id=event)
        self.assertEqual(response.status_code, 202)
        self.assertIs(actor.call_args.kwargs["require_verified_email"], True)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["actor_id"], envelope["data"]), (ACTOR, {**body, "event_id": str(event)}))
        peer.return_value = Response(b"", status=204)
        reservation = uuid4()
        self.call({"DELETE": "reservation_release"}, method="DELETE", headers={"HTTP_IDEMPOTENCY_KEY": KEY},
                  reservation_id=reservation)
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["data"], {"reservation_id": str(reservation)})
        self.assertIs(actor.call_args.kwargs["require_verified_email"], False)

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_orders_need_a_verified_email_to_create_and_carry_only_path_ids(self, actor, peer):
        peer.return_value = Response(b'{"id":"x"}', status=202)
        event, reservation = uuid4(), uuid4()
        response = self.call({"POST": "order_create"}, body={"reservation_id": str(reservation)},
                             headers={"HTTP_IDEMPOTENCY_KEY": KEY}, event_id=event)
        self.assertEqual(response.status_code, 202)
        self.assertIs(actor.call_args.kwargs["require_verified_email"], True)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["actor_id"], envelope["data"]),
                         (ACTOR, {"reservation_id": str(reservation), "event_id": str(event)}))
        order = uuid4()
        self.call({"POST": "order_cancel"}, body={"version": 1, "reason_code": "changed_mind"},
                  headers={"HTTP_IDEMPOTENCY_KEY": KEY}, order_id=order)
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["data"],
                         {"version": 1, "reason_code": "changed_mind", "order_id": str(order)})
        self.assertIs(actor.call_args.kwargs["require_verified_email"], False)
        peer.reset_mock()
        self.assertEqual(self.call({"GET": "order_list"}, method="GET", query="?buyer=x").status_code, 400)
        peer.assert_not_called()

    def test_unsupported_methods_answer_json_405(self):
        response = self.call({"GET": "organizer_get"}, method="PUT")
        self.assertEqual((response.status_code, response["Allow"]), (405, "GET"))

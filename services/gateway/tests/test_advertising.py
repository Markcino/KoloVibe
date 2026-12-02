"""Gateway behaviour for Advertising routes: closed by default; authenticate, bind actor, bound, forward; no rules here."""
import json
from unittest.mock import patch
from uuid import uuid4

from django.http import JsonResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from service.advertising import OPERATIONS, advertising_endpoint as events_endpoint
from service.routes import advertising as event_routes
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

    @override_settings(ENVIRONMENT="local", LOCAL_ADVERTISING_ENABLED=True)
    def test_local_flag_opens_exactly_the_routed_operations(self):
        routed = {name for pattern in event_routes.patterns()
                  for name in pattern.default_args["operations"].values()}
        self.assertEqual(routed, set(OPERATIONS))

    @patch("service.business.signed_internal_request")
    def test_anonymous_request_never_reaches_advertising(self, peer):
        self.assertEqual(self.call({"GET": "advertiser_list_mine"}, method="GET").status_code, 401)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "creator"))
    def test_actor_comes_from_the_session_and_the_path_names_the_organizer(self, actor, peer):
        peer.return_value = Response(json.dumps({"id": "x"}).encode(), status=202)
        organizer = uuid4()
        response = self.call({"POST": "advertiser_close"}, body={"version": 1},
                             headers={"HTTP_IDEMPOTENCY_KEY": KEY, "HTTP_X_STEP_UP_TOKEN": "t" * 40},
                             advertiser_id=organizer)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(peer.call_args.args[:2], ("advertising", "/internal/advertising/advertiser_close"))
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual(envelope, {"actor_id": ACTOR, "role": "creator", "mfa_verified": False,
                                    "email_verified": False, "idempotency_key": KEY, "origin": None,
                                    "step_up": None, "data": {"version": 1, "advertiser_id": str(organizer)}})

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_registration_and_redemption_demand_a_verified_email(self, actor, peer):
        peer.return_value = Response(b'{"id":"x"}', status=202)
        for operation in ("advertiser_register", "invitation_redeem"):
            self.call({"POST": operation}, body={}, headers={"HTTP_IDEMPOTENCY_KEY": KEY})
            self.assertIs(actor.call_args.kwargs["require_verified_email"], True, operation)

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_malformed_requests_are_refused_before_forwarding(self, actor, peer):
        organizer = uuid4()
        cases = [dict(operations={"GET": "advertiser_list_mine"}, method="GET", query="?role=admin"),
                 dict(operations={"GET": "advertiser_get"}, method="GET", body={"x": 1}, advertiser_id=organizer),
                 dict(operations={"POST": "invitation_create"}, body={"advertiser_id": str(uuid4()), "role": "analyst"},
                      advertiser_id=organizer),
                 dict(operations={"POST": "advertiser_register"}, body={"a": 1}, headers={"HTTP_IDEMPOTENCY_KEY": "short"})]
        for case in cases:
            self.assertEqual(self.call(**case).status_code, 400, case)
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
    def test_review_and_suspension_routes_take_mfa_staff_with_a_verified_email(self, principal, peer):
        principal.return_value = JsonResponse({"detail": "Forbidden"}, status=403)
        self.assertEqual(self.call({"GET": "review_queue"}, method="GET").status_code, 403)
        peer.assert_not_called()
        peer.return_value = Response(b'{"items":[],"next_cursor":null}')
        for role in ("moderator", "administrator"):
            principal.return_value = (ACTOR, role)
            self.assertEqual(self.call({"GET": "review_queue"}, method="GET").status_code, 200, role)
            self.assertEqual(principal.call_args.kwargs, {"require_verified_email": True})
            envelope = json.loads(peer.call_args.kwargs["payload"])
            self.assertEqual((envelope["role"], envelope["mfa_verified"], envelope["email_verified"],
                              envelope["step_up"]), (role, True, True, None))
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["data"], {})
        advertiser = str(uuid4())
        self.call({"POST": "advertiser_suspend"}, body={"version": 1, "reason_code": "policy_breach"},
                  headers={"HTTP_IDEMPOTENCY_KEY": KEY, "HTTP_X_STEP_UP_TOKEN": "client-sent"},
                  advertiser_id=advertiser)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["step_up"], envelope["data"]["advertiser_id"]), (None, advertiser))

    def test_unsupported_methods_answer_json_405(self):
        response = self.call({"GET": "advertiser_get"}, method="PUT")
        self.assertEqual((response.status_code, response["Allow"]), (405, "GET"))

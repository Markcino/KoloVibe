"""Gateway behaviour for Advertising routes: closed by default; authenticate, bind actor, bound, forward; no rules here."""
import io
import json
from urllib.error import HTTPError
from unittest.mock import patch
from uuid import uuid4

from django.http import JsonResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from service.advertising import OPERATIONS, STEP_UP, advertising_endpoint as events_endpoint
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
                             headers={"HTTP_IDEMPOTENCY_KEY": KEY}, advertiser_id=organizer)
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
                  headers={"HTTP_IDEMPOTENCY_KEY": KEY}, advertiser_id=advertiser)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["step_up"], envelope["data"]["advertiser_id"]), (None, advertiser))

    def test_campaign_and_creative_routes_follow_the_account_flag_and_review_the_admin_flag(self):
        team = {"campaign_list", "campaign_get", "campaign_create", "campaign_update", "campaign_submit",
                "campaign_cancel", "creative_create", "creative_get", "creative_version_list",
                "creative_version_create", "creative_version_submit"}
        review = {f"{kind}_review_{step}" for kind in ("campaign", "creative")
                  for step in ("queue", "case", "claim", "decide")}

        def routed(flags):
            with override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset(flags)):
                return {name for pattern in event_routes.patterns()
                        for name in pattern.default_args["operations"].values()}

        self.assertEqual(routed(set()), set())
        self.assertTrue(team <= routed({"advertiser_accounts"}))
        self.assertFalse(review & routed({"advertiser_accounts"}))
        self.assertTrue(review <= routed({"advertising_admin"}))
        self.assertFalse(team & routed({"advertising_admin"}))

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "creator"))
    def test_campaign_and_creative_commands_carry_every_path_id_and_refuse_collisions(self, actor, peer):
        peer.return_value = Response(b'{"id":"x"}', status=202)
        advertiser, campaign, creative, version = uuid4(), uuid4(), uuid4(), uuid4()
        ids = {"advertiser_id": str(advertiser), "campaign_id": str(campaign), "creative_id": str(creative),
               "version_id": str(version)}
        response = self.call({"POST": "creative_version_submit"}, body={"version": 1},
                             headers={"HTTP_IDEMPOTENCY_KEY": KEY}, advertiser_id=advertiser, campaign_id=campaign,
                             creative_id=creative, version_id=version)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(peer.call_args.args[:2], ("advertising", "/internal/advertising/creative_version_submit"))
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["actor_id"], envelope["mfa_verified"], envelope["step_up"], envelope["data"]),
                         (ACTOR, False, None, {"version": 1, **ids}))
        self.assertIs(actor.call_args.kwargs["require_verified_email"], False)
        self.call({"PATCH": "campaign_update"}, method="PATCH", body={"version": 2, "name": "Launch"},
                  headers={"HTTP_IDEMPOTENCY_KEY": KEY, "HTTP_X_STEP_UP_TOKEN": "t" * 40},
                  advertiser_id=advertiser, campaign_id=campaign)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["step_up"], envelope["data"]),
                         (None, {"version": 2, "name": "Launch", "advertiser_id": str(advertiser),
                                 "campaign_id": str(campaign)}))
        peer.return_value = Response(b'{"items":[],"next_cursor":null}')
        self.call({"GET": "creative_version_list"}, method="GET", query="?limit=2", advertiser_id=advertiser,
                  campaign_id=campaign, creative_id=creative)
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["data"],
                         {"limit": "2", "advertiser_id": str(advertiser), "campaign_id": str(campaign),
                          "creative_id": str(creative)})
        peer.reset_mock()
        cases = [dict(operations={"POST": "campaign_create"}, body={"advertiser_id": str(uuid4())},
                      advertiser_id=advertiser),
                 dict(operations={"POST": "creative_create"}, body={"campaign_id": str(uuid4())},
                      advertiser_id=advertiser, campaign_id=campaign),
                 dict(operations={"GET": "campaign_list"}, method="GET", query="?state=active",
                      advertiser_id=advertiser),
                 dict(operations={"GET": "campaign_get"}, method="GET", body={"x": 1}, advertiser_id=advertiser,
                      campaign_id=campaign)]
        for case in cases:
            self.assertEqual(self.call(headers={"HTTP_IDEMPOTENCY_KEY": KEY}, **case).status_code, 400, case)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    def test_campaign_and_creative_routes_refuse_anonymous_callers_before_advertising(self, peer):
        advertiser = uuid4()
        self.assertEqual(self.call({"GET": "campaign_list"}, method="GET", advertiser_id=advertiser).status_code, 401)
        self.assertEqual(self.call({"POST": "campaign_create"}, body={}, advertiser_id=advertiser).status_code, 401)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    @patch("service.events.principal")
    def test_campaign_and_creative_review_take_mfa_staff_with_a_verified_email(self, principal, peer):
        principal.return_value = JsonResponse({"detail": "Forbidden"}, status=403)
        for operation in ("campaign_review_queue", "creative_review_queue"):
            self.assertEqual(self.call({"GET": operation}, method="GET").status_code, 403)
        peer.assert_not_called()
        campaign, version = uuid4(), uuid4()
        for role in ("moderator", "administrator"):
            principal.return_value = (ACTOR, role)
            peer.return_value = Response(b'{"items":[],"next_cursor":null}')
            for operation in ("campaign_review_queue", "creative_review_queue"):
                response = self.call({"GET": operation}, method="GET", query="?assignment=me&limit=5")
                self.assertEqual(response.status_code, 200, (role, operation))
                self.assertEqual(principal.call_args.kwargs, {"require_verified_email": True})
                envelope = json.loads(peer.call_args.kwargs["payload"])
                self.assertEqual((envelope["role"], envelope["mfa_verified"], envelope["email_verified"],
                                  envelope["data"]), (role, True, True, {"assignment": "me", "limit": "5"}))
            peer.return_value = Response(b'{"id":"x"}', status=202)
            self.call({"POST": "campaign_review_decide"}, body={"outcome": "approve", "reason_code": "ok"},
                      headers={"HTTP_IDEMPOTENCY_KEY": KEY, "HTTP_X_STEP_UP_TOKEN": "client-sent"},
                      campaign_id=campaign)
            envelope = json.loads(peer.call_args.kwargs["payload"])
            self.assertEqual((envelope["step_up"], envelope["data"]["campaign_id"]), (None, str(campaign)))
            self.call({"POST": "creative_review_claim"}, body={"version": 1}, headers={"HTTP_IDEMPOTENCY_KEY": KEY},
                      version_id=version)
            self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["data"],
                             {"version": 1, "version_id": str(version)})
        peer.reset_mock()
        self.assertEqual(self.call({"GET": "creative_review_case"}, method="GET", query="?advertiser_id=x",
                                   version_id=version).status_code, 400)
        peer.assert_not_called()

    def test_unsupported_methods_answer_json_405(self):
        response = self.call({"GET": "advertiser_get"}, method="PUT")
        self.assertEqual((response.status_code, response["Allow"]), (405, "GET"))


class AdDecisionGatewayTests(SimpleTestCase):
    """#322 A4: the sponsored-item decision route, behind the closed `ad_delivery` capability."""

    def call(self, body, **ids):
        request = RequestFactory().post("/api/v1/x", json.dumps(body), content_type="application/json")
        return events_endpoint(request, {"POST": "ad_decision"}, **ids)

    @override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset({"advertiser_accounts",
                                                                              "advertising_admin"}))
    def test_staging_never_routes_the_decision(self):
        routed = {name for pattern in event_routes.patterns() for name in pattern.default_args["operations"].values()}
        self.assertNotIn("ad_decision", routed)

    @override_settings(ENVIRONMENT="local", LOCAL_ADVERTISING_ENABLED=False)
    def test_the_local_flag_is_closed_by_default(self):
        self.assertEqual(event_routes.patterns(), [])

    @override_settings(ENVIRONMENT="local", LOCAL_ADVERTISING_ENABLED=True)
    def test_the_route_names_the_placement(self):
        decision = [p for p in event_routes.patterns() if p.default_args["operations"] == {"POST": "ad_decision"}]
        self.assertEqual([str(p.pattern) for p in decision], ["api/v1/ad-placements/<uuid:placement_id>/decision"])

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_the_actor_is_the_session_and_a_collapsed_slot_passes_through(self, actor, peer):
        placement = uuid4()
        body = {"consent_version": 1, "format": "native", "organic_position": 4}
        peer.return_value = Response(b"", status=204)
        response = self.call(body, placement_id=placement)
        self.assertEqual(response.status_code, 204)
        self.assertIs(actor.call_args.kwargs["require_verified_email"], True)
        self.assertEqual(peer.call_args.args[:2], ("advertising", "/internal/advertising/ad_decision"))
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual(envelope["actor_id"], ACTOR)
        self.assertEqual(envelope["data"], {**body, "placement_id": str(placement)})
        self.assertNotIn("consent", json.dumps(envelope).replace("consent_version", ""))
        peer.reset_mock()
        # The client cannot name another placement in the body (Advertising refuses any other unknown field).
        self.assertEqual(self.call({**body, "placement_id": str(uuid4())}, placement_id=placement).status_code, 400)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    def test_anonymous_never_reaches_advertising(self, peer):
        self.assertEqual(self.call({}, placement_id=uuid4()).status_code, 401)
        peer.assert_not_called()


class AdSignalGatewayTests(SimpleTestCase):
    """#322 A5: impression and click reports, behind the same closed `ad_delivery` capability as the decision."""

    def call(self, operation, body, **ids):
        request = RequestFactory().post("/api/v1/x", json.dumps(body), content_type="application/json",
                                        HTTP_IDEMPOTENCY_KEY=KEY)
        return events_endpoint(request, {"POST": operation}, **ids)

    @override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset({"advertiser_accounts",
                                                                              "advertising_admin"}))
    def test_staging_never_routes_the_reports(self):
        routed = {name for pattern in event_routes.patterns() for name in pattern.default_args["operations"].values()}
        self.assertFalse(routed & {"ad_impression", "ad_click"})

    @override_settings(ENVIRONMENT="local", LOCAL_ADVERTISING_ENABLED=True)
    def test_the_routes_name_the_decision(self):
        found = {p.default_args["operations"]["POST"]: str(p.pattern) for p in event_routes.patterns()
                 if p.default_args["operations"].get("POST") in ("ad_impression", "ad_click")}
        self.assertEqual(found, {"ad_impression": "api/v1/ad-decisions/<uuid:decision_id>/impression",
                                 "ad_click": "api/v1/ad-decisions/<uuid:decision_id>/click"})

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_the_actor_is_the_session_and_the_decision_is_the_path(self, actor, peer):
        decision = uuid4()
        for operation, body, answer in (("ad_impression", {"mac": "a" * 64, "visible_ms": 1200}, Response(b"", 204)),
                                        ("ad_click", {"mac": "a" * 64},
                                         Response(json.dumps({"decision_id": str(decision), "accepted": True,
                                                              "destination": {"kind": "event", "ref": "x"}}).encode(),
                                                  202))):
            with self.subTest(operation=operation):
                peer.reset_mock()
                peer.return_value = answer
                response = self.call(operation, body, decision_id=decision)
                self.assertEqual(response.status_code, answer.status)
                self.assertIs(actor.call_args.kwargs["require_verified_email"], True)
                self.assertEqual(peer.call_args.args[:2], ("advertising", f"/internal/advertising/{operation}"))
                envelope = json.loads(peer.call_args.kwargs["payload"])
                self.assertEqual(envelope["actor_id"], ACTOR)
                self.assertEqual(envelope["idempotency_key"], KEY)
                self.assertEqual(envelope["data"], {**body, "decision_id": str(decision)})
                self.assertIn("no-store", response["Cache-Control"])
                # The body cannot name another decision than the path.
                peer.reset_mock()
                self.assertEqual(self.call(operation, {**body, "decision_id": str(uuid4())},
                                           decision_id=decision).status_code, 400)
                peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_the_service_rate_limit_answer_passes_through(self, actor, peer):
        body = json.dumps({"detail": "Too many requests", "code": "rate_limited"}).encode()
        peer.side_effect = HTTPError("http://advertising", 429, "Too Many Requests", {}, io.BytesIO(body))
        response = self.call("ad_impression", {"mac": "a" * 64, "visible_ms": 1200}, decision_id=uuid4())
        self.assertEqual(response.status_code, 429)

    @patch("service.business.signed_internal_request")
    def test_anonymous_never_reaches_advertising(self, peer):
        for operation in ("ad_impression", "ad_click"):
            self.assertEqual(self.call(operation, {}, decision_id=uuid4()).status_code, 401)
        peer.assert_not_called()


TOKEN = "s" * 43
PROOF = "p" * 64


def advertising_digest(operation_id, command):
    """services/advertising/service/step_up.action_digest, written out independently of the Gateway helper."""
    import hashlib
    canonical = json.dumps({"operation": operation_id, "command": command}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


@patch("service.business.signed_internal_request")
@patch("service.events._invoke")
@patch("service.events.authenticated_actor", return_value=(ACTOR, "creator"))
@patch("service.events.principal", return_value=(ACTOR, "administrator"))
class AdvertisingStepUpAttestationTests(SimpleTestCase):
    """Audit BE-04: the Gateway attests Identity proofs bound to the exact Advertising operation, object and command."""
    call = EventsGatewayTests.call
    # operation, HTTP method, DOC-205 purpose, the path ids, the resource path id (or None), the body
    CASES = (
        ("member_update", "PATCH", "p2_patch_advertisers_id_members_member", ("advertiser_id", "member_id"),
         "advertiser_id", {"role": "analyst", "version": 1}),
        ("member_remove", "DELETE", "p2_delete_advertisers_id_members_member", ("advertiser_id", "member_id"),
         "advertiser_id", None),
        ("advertiser_close", "POST", "p2_post_advertisers_id_close", ("advertiser_id",), "advertiser_id",
         {"version": 1}),
        ("advertiser_suspend", "POST", "p2_post_admin_advertisers_id_suspend", ("advertiser_id",), "advertiser_id",
         {"version": 1, "reason_code": "policy_breach"}),
        ("advertiser_restore", "POST", "p2_post_admin_advertisers_id_restore", ("advertiser_id",), "advertiser_id",
         {"version": 2, "reason_code": "appeal_upheld"}),
        ("campaign_suspend", "POST", "p2_post_admin_campaigns_id_suspend", ("campaign_id",), "campaign_id",
         {"version": 1, "reason_code": "fraud_signal"}),
        ("campaign_restore", "POST", "p2_post_admin_campaigns_id_restore", ("campaign_id",), "campaign_id",
         {"version": 2, "reason_code": "appeal_upheld"}),
        ("campaign_budget_change", "POST", "p2_post_advertisers_id_campaigns_campaign_budget",
         ("advertiser_id", "campaign_id"), "campaign_id",
         {"version": 1, "budget": {"currency": "USD", "amount_minor": 5000}}),
        ("campaign_rate_set", "POST", "p2_post_admin_campaigns_id_rate", ("campaign_id",), "campaign_id",
         {"version": 1, "micro_minor_per_impression": 1500}),
        ("grant_list", "GET", "p2_get_admin_ad_grants", (), None, None),
        ("grant_create", "POST", "p2_post_admin_ad_grants", (), None,
         {"account_id": str(uuid4()), "grant": "ad_review", "reason_code": "pilot_cohort"}),
        ("grant_revoke", "DELETE", "p2_delete_admin_ad_grants_id", ("grant_id",), "grant_id", None),
    )

    def headers(self, proof=PROOF):
        return {"HTTP_IDEMPOTENCY_KEY": KEY, "HTTP_AUTHORIZATION": f"Bearer {TOKEN}", "HTTP_X_STEP_UP_TOKEN": proof}

    def identity(self, invoke, *, account=ACTOR, **override):
        def answer(path, payload, ok):
            body = {"account_id": account, "purpose": payload["purpose"], "resource_id": payload["resource_id"],
                    "action_digest": payload["action_digest"], **override}
            return JsonResponse(body)
        invoke.side_effect = answer

    def test_the_table_covers_exactly_the_cases(self, principal, actor, invoke, peer):
        self.assertEqual({case[0]: (case[2], case[4]) for case in self.CASES}, STEP_UP)

    def test_a_proof_is_consumed_for_this_operation_object_and_command_and_attested(self, principal, actor, invoke,
                                                                                   peer):
        self.identity(invoke)
        peer.return_value = Response(b'{"id":"x"}', status=202)
        for operation, method, purpose, fields, resource_field, body in self.CASES:
            with self.subTest(operation):
                ids = {field: uuid4() for field in fields}
                response = self.call({method: operation}, method=method, body=body, headers=self.headers(), **ids)
                self.assertEqual(response.status_code, 202)
                command = {**(body or {}), **{field: str(value) for field, value in ids.items()}}
                digest = advertising_digest(purpose, command)
                resource = None if resource_field is None else str(ids[resource_field])
                path, payload, ok = invoke.call_args.args
                self.assertEqual(path, "/internal/auth/step-up/consume")
                self.assertEqual(payload, {"access_token": TOKEN, "step_up_token": PROOF, "purpose": purpose,
                                           "audience": "advertising", "resource_id": resource,
                                           "action_digest": digest})
                envelope = json.loads(peer.call_args.kwargs["payload"])
                self.assertEqual(peer.call_args.args[:2], ("advertising", f"/internal/advertising/{operation}"))
                self.assertEqual(envelope["data"], command)
                self.assertEqual(envelope["step_up"], {"purpose": purpose, "resource_id": resource,
                                                       "action_digest": digest})

    def test_identity_refusal_or_a_foreign_or_mismatched_answer_forwards_nothing(self, principal, actor, invoke,
                                                                                 peer):
        campaign = uuid4()
        body = {"version": 1, "reason_code": "fraud_signal"}

        def suspend():
            return self.call({"POST": "campaign_suspend"}, body=body, headers=self.headers(),
                             campaign_id=campaign).status_code

        invoke.side_effect = None
        invoke.return_value = JsonResponse({"detail": "Step-up required"}, status=403)
        self.assertEqual(suspend(), 403)
        invoke.return_value = JsonResponse({"detail": "Invalid session"}, status=401)
        self.assertEqual(suspend(), 401)
        invoke.return_value = JsonResponse({"detail": "x"}, status=500)
        self.assertEqual(suspend(), 503)
        self.identity(invoke, account=str(uuid4()))  # a proof of another person
        self.assertEqual(suspend(), 403)
        for override in ({"resource_id": str(uuid4())}, {"action_digest": "0" * 64},
                         {"purpose": "p2_post_admin_campaigns_id_restore"}, {"extra": True}):
            with self.subTest(override=override):
                self.identity(invoke, **override)
                self.assertEqual(suspend(), 503)
        peer.assert_not_called()

    def test_a_malformed_proof_a_missing_bearer_or_a_refused_principal_never_reaches_identity(self, principal, actor,
                                                                                              invoke, peer):
        body = {"version": 1, "micro_minor_per_impression": 1500}
        for proof in ("short", "x" * 129):
            self.assertEqual(self.call({"POST": "campaign_rate_set"}, body=body, headers=self.headers(proof),
                                       campaign_id=uuid4()).status_code, 400)
        headers = self.headers()
        del headers["HTTP_AUTHORIZATION"]
        self.assertEqual(self.call({"POST": "campaign_rate_set"}, body=body, headers=headers,
                                   campaign_id=uuid4()).status_code, 401)
        principal.return_value = JsonResponse({"detail": "Forbidden"}, status=403)
        self.assertEqual(self.call({"POST": "campaign_rate_set"}, body=body, headers=self.headers(),
                                   campaign_id=uuid4()).status_code, 403)
        invoke.assert_not_called()
        peer.assert_not_called()

    def test_without_a_proof_advertising_decides_and_other_operations_never_forward_one(self, principal, actor,
                                                                                        invoke, peer):
        peer.return_value = Response(b'{"id":"x"}', status=202)
        headers = self.headers()
        del headers["HTTP_X_STEP_UP_TOKEN"]
        self.call({"POST": "campaign_budget_change"}, body={"version": 1, "budget": {}}, headers=headers,
                  advertiser_id=uuid4(), campaign_id=uuid4())
        self.assertIsNone(json.loads(peer.call_args.kwargs["payload"])["step_up"])
        for operation, ids in (("creative_appeal_decide", {"version_id": uuid4()}),
                               ("campaign_update", {"advertiser_id": uuid4(), "campaign_id": uuid4()})):
            with self.subTest(operation):
                self.call({"POST": operation}, body={"version": 1}, headers=self.headers(), **ids)
                self.assertIsNone(json.loads(peer.call_args.kwargs["payload"])["step_up"])
        invoke.assert_not_called()


class AdvertisingNewRouteTests(SimpleTestCase):
    """Audit BE-03: the six built operations are routed behind the existing closed flags, and only there."""
    call = EventsGatewayTests.call
    TEAM = {"campaign_budget_change": "api/v1/advertisers/<uuid:advertiser_id>/campaigns/<uuid:campaign_id>/budget",
            "creative_appeal": "api/v1/advertisers/<uuid:advertiser_id>/campaigns/<uuid:campaign_id>/creatives/"
                               "<uuid:creative_id>/versions/<uuid:version_id>/appeal"}
    ADMIN = {"campaign_suspend": "api/v1/admin/campaigns/<uuid:campaign_id>/suspend",
             "campaign_restore": "api/v1/admin/campaigns/<uuid:campaign_id>/restore",
             "campaign_rate_set": "api/v1/admin/campaigns/<uuid:campaign_id>/rate",
             "creative_appeal_decide": "api/v1/admin/creatives/appeals/<uuid:version_id>/decision"}

    def routes(self, flags):
        with override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset(flags)):
            return {p.default_args["operations"].get("POST"): str(p.pattern) for p in event_routes.patterns()}

    def test_team_routes_follow_the_account_flag_and_admin_routes_the_admin_flag(self):
        self.assertEqual(self.routes(set()), {})
        team, admin = self.routes({"advertiser_accounts"}), self.routes({"advertising_admin"})
        for name, url in self.TEAM.items():
            self.assertEqual(team.get(name), url)
            self.assertNotIn(name, admin)
        for name, url in self.ADMIN.items():
            self.assertEqual(admin.get(name), url)
            self.assertNotIn(name, team)

    @override_settings(ENVIRONMENT="staging")
    def test_no_default_staging_capability_opens_them(self):
        from django.conf import settings
        self.assertFalse((set(self.TEAM) | set(self.ADMIN))
                         & set(self.routes(getattr(settings, "STAGING_CAPABILITIES", set()))))

    def test_the_gates_match_the_service_registrations(self):
        self.assertEqual({name: OPERATIONS[name][:2] for name in (*self.TEAM, *self.ADMIN)},
                         {"campaign_budget_change": ("customer", False), "creative_appeal": ("customer", False),
                          "campaign_suspend": ("staff", True), "campaign_restore": ("staff", True),
                          "campaign_rate_set": ("staff", True), "creative_appeal_decide": ("administrator", True)})

    @patch("service.business.signed_internal_request")
    @patch("service.events.principal", return_value=(ACTOR, "moderator"))
    def test_the_appeal_decision_is_for_administrators_only(self, principal, peer):
        self.assertEqual(self.call({"POST": "creative_appeal_decide"}, body={"version": 1},
                                   headers={"HTTP_IDEMPOTENCY_KEY": KEY}, version_id=uuid4()).status_code, 403)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    def test_anonymous_callers_never_reach_advertising(self, peer):
        for operation, ids in (("campaign_budget_change", {"advertiser_id": uuid4(), "campaign_id": uuid4()}),
                               ("campaign_rate_set", {"campaign_id": uuid4()}),
                               ("creative_appeal_decide", {"version_id": uuid4()})):
            self.assertEqual(self.call({"POST": operation}, body={}, **ids).status_code, 401, operation)
        peer.assert_not_called()


class AdFraudRouteTests(SimpleTestCase):
    """Audit BE-26: the invalid-traffic signal reads are routed behind the admin flag, for MFA staff only, reads only."""

    def call(self, operations, query="", **ids):
        request = RequestFactory().generic("GET", "/api/v1/admin/ad-fraud" + query, "")
        return events_endpoint(request, operations, **ids)

    def test_the_reads_open_with_the_admin_flag_only_and_need_no_step_up(self):
        def routed(flags):
            with override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset(flags)):
                return {str(pattern.pattern): pattern.default_args["operations"] for pattern in event_routes.patterns()}

        self.assertFalse({"api/v1/admin/ad-fraud", "api/v1/admin/ad-fraud/<uuid:signal_id>"}
                         & set(routed({"advertiser_accounts", "ad_delivery"})))
        admin = routed({"advertising_admin"})
        self.assertEqual(admin["api/v1/admin/ad-fraud"], {"GET": "fraud_signal_queue"})
        self.assertEqual(admin["api/v1/admin/ad-fraud/<uuid:signal_id>"], {"GET": "fraud_signal_case"})
        self.assertFalse({"fraud_signal_queue", "fraud_signal_case"} & set(STEP_UP))

    @patch("service.business.signed_internal_request")
    @patch("service.events.principal")
    def test_staff_reads_forward_the_signal_id_and_the_page_with_mfa_and_a_verified_email(self, principal, peer):
        principal.return_value = JsonResponse({"detail": "Forbidden"}, status=403)
        self.assertEqual(self.call({"GET": "fraud_signal_queue"}).status_code, 403)
        peer.assert_not_called()
        signal = str(uuid4())
        for role in ("moderator", "administrator"):
            principal.return_value = (ACTOR, role)
            peer.return_value = Response(b'{"items":[],"next_cursor":null}')
            cursor = str(uuid4())
            self.assertEqual(self.call({"GET": "fraud_signal_queue"}, query=f"?cursor={cursor}&limit=5").status_code,
                             200, role)
            self.assertEqual(principal.call_args.kwargs, {"require_verified_email": True})
            self.assertEqual(peer.call_args.args[:2], ("advertising", "/internal/advertising/fraud_signal_queue"))
            envelope = json.loads(peer.call_args.kwargs["payload"])
            self.assertEqual((envelope["role"], envelope["mfa_verified"], envelope["step_up"], envelope["data"]),
                             (role, True, None, {"cursor": cursor, "limit": "5"}))
            peer.return_value = Response(json.dumps({"id": signal}).encode())
            self.assertEqual(self.call({"GET": "fraud_signal_case"}, signal_id=signal).status_code, 200)
            self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["data"], {"signal_id": signal})

    @patch("service.business.signed_internal_request")
    @patch("service.events.principal", return_value=(ACTOR, "moderator"))
    def test_an_unlisted_query_parameter_is_refused_before_forwarding(self, principal, peer):
        self.assertEqual(self.call({"GET": "fraud_signal_queue"}, query="?state=dismissed").status_code, 400)
        self.assertEqual(self.call({"GET": "fraud_signal_case"}, query="?x=1", signal_id=str(uuid4())).status_code,
                         400)
        peer.assert_not_called()

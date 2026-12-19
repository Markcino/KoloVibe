"""Issues 314 and 317: Gateway Finance staff routes. Closed by default; MFA administrator with a verified email;
Idempotency-Key on writes; Identity step-up consumed for the Finance purpose, resource and exact command, attested
with the account; nothing forwarded on a refusal."""
import hashlib
import json
from unittest.mock import patch
from uuid import uuid4

from django.http import JsonResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from service.finance import OPERATIONS, STEP_UP, finance_endpoint
from service.routes import finance as finance_routes
from .test_events import Response

ACTOR = str(uuid4())
KEY = "idem-key-0123456789"
TOKEN = "access-token"
PROOF = "p" * 40


def finance_digest(purpose, command):
    """services/finance/service/authority.py action_digest, written out independently of the Gateway helper."""
    canonical = json.dumps({"operation": purpose, "command": command}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def call(operations, *, method="POST", body=None, query="", headers=None, **ids):
    data = json.dumps(body) if body is not None else ""
    request = RequestFactory().generic(method, "/api/v1/x" + query, data, content_type="application/json",
                                       **(headers or {}))
    return finance_endpoint(request, operations, **ids)


class FinanceRouteTests(SimpleTestCase):
    @override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset({"finance"}))
    def test_routes_are_closed_in_staging_even_if_named(self):
        # The staging policy has no `finance` capability, and the Gateway refuses it in staging even if named.
        self.assertEqual(finance_routes.patterns(), [])

    @override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset())
    def test_routes_are_closed_by_default(self):
        self.assertEqual(finance_routes.patterns(), [])

    @override_settings(ENVIRONMENT="production")
    def test_routes_are_closed_outside_local_and_staging(self):
        self.assertEqual(finance_routes.patterns(), [])

    @override_settings(ENVIRONMENT="local", LOCAL_FINANCE_ENABLED=True)
    def test_local_flag_opens_exactly_the_routed_operations(self):
        routed = {name for pattern in finance_routes.patterns()
                  for name in pattern.default_args["operations"].values()}
        self.assertEqual(routed, set(OPERATIONS))
        self.assertEqual(set(STEP_UP), {name for name, (write, _) in OPERATIONS.items() if write})


@patch("service.business.signed_internal_request")
class FinanceGatewayTests(SimpleTestCase):
    def test_anonymous_request_never_reaches_finance(self, peer):
        self.assertEqual(call({"GET": "staff_grant_list"}, method="GET").status_code, 401)
        peer.assert_not_called()

    @patch("service.finance.principal", return_value=(ACTOR, "moderator"))
    def test_only_an_administrator_is_forwarded(self, principal, peer):
        self.assertEqual(call({"GET": "staff_grant_list"}, method="GET").status_code, 403)
        self.assertEqual(principal.call_args.kwargs, {"require_verified_email": True})
        peer.assert_not_called()

    @patch("service.finance.principal", return_value=JsonResponse({"detail": "Forbidden"}, status=403))
    def test_a_session_without_mfa_is_refused_by_the_principal_check(self, principal, peer):
        self.assertEqual(call({"GET": "staff_period_list"}, method="GET").status_code, 403)
        peer.assert_not_called()

    @patch("service.finance.principal", return_value=(ACTOR, "administrator"))
    def test_reads_forward_the_bound_actor_and_declared_query_only(self, principal, peer):
        peer.return_value = Response(b'{"items":[],"next_cursor":null}', status=200)
        response = call({"GET": "staff_period_list"}, method="GET", query="?limit=5",
                        headers={"HTTP_X_STEP_UP_TOKEN": PROOF})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(peer.call_args.args[:2], ("finance", "/internal/finance/staff_period_list"))
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual(envelope, {"actor_id": ACTOR, "role": "administrator", "mfa_verified": True,
                                    "email_verified": True, "idempotency_key": None, "origin": None,
                                    "data": {"limit": "5"}, "step_up": None})  # a read never forwards a proof
        self.assertEqual(call({"GET": "staff_period_list"}, method="GET", query="?cursor=x").status_code, 400)
        self.assertEqual(call({"GET": "staff_period_list"}, method="POST").status_code, 405)

    @patch("service.finance.principal", return_value=(ACTOR, "administrator"))
    def test_a_write_needs_an_idempotency_key(self, principal, peer):
        self.assertEqual(call({"POST": "staff_period_close_request"}, body={}, period_id=uuid4()).status_code, 400)
        peer.assert_not_called()

    @patch("service.finance.principal", return_value=(ACTOR, "administrator"))
    def test_a_write_without_a_proof_is_forwarded_with_none_for_finance_to_refuse_or_replay(self, principal, peer):
        peer.return_value = Response(b'{"detail":"Finance staff request refused","code":"step_up_required"}')
        period = uuid4()
        call({"POST": "staff_period_close_request"}, body={}, headers={"HTTP_IDEMPOTENCY_KEY": KEY},
             period_id=period)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["step_up"], envelope["data"], envelope["idempotency_key"]),
                         (None, {"period_id": str(period)}, KEY))


@patch("service.business.signed_internal_request")
@patch("service.finance._invoke")
@patch("service.finance.principal", return_value=(ACTOR, "administrator"))
class FinanceStepUpAttestationTests(SimpleTestCase):
    SUBJECT, CHANGE, PERIOD = str(uuid4()), uuid4(), uuid4()

    def cases(self):
        return (
            ("staff_grant_change_request", "finance.grant_change_request", {}, self.SUBJECT,
             {"action": "grant", "account_id": self.SUBJECT, "grant": "fin_preparer", "environment": "sandbox",
              "reason_code": "onboarding"}),
            ("staff_grant_change_decide", "finance.grant_change_decision", {"change_id": self.CHANGE},
             str(self.CHANGE), {"outcome": "approved", "request_digest": "a" * 64}),
            ("staff_period_close_request", "finance.period_close_request", {"period_id": self.PERIOD},
             str(self.PERIOD), {}),
            ("staff_period_close_approve", "finance.period_close_approval", {"period_id": self.PERIOD},
             str(self.PERIOD), {}),
        )

    def headers(self, proof=PROOF):
        return {"HTTP_IDEMPOTENCY_KEY": KEY, "HTTP_AUTHORIZATION": f"Bearer {TOKEN}", "HTTP_X_STEP_UP_TOKEN": proof}

    def identity(self, invoke, *, account=ACTOR, **override):
        def answer(path, payload, ok):
            return JsonResponse({"account_id": account, "purpose": payload["purpose"],
                                 "resource_id": payload["resource_id"], "action_digest": payload["action_digest"],
                                 **override})
        invoke.side_effect = answer

    def test_a_proof_is_consumed_for_this_purpose_resource_and_command_and_attested(self, principal, invoke, peer):
        self.identity(invoke)
        peer.return_value = Response(b'{"id":"x"}', status=202)
        for operation, purpose, ids, resource, body in self.cases():
            with self.subTest(operation):
                response = call({"POST": operation}, body=body, headers=self.headers(), **ids)
                self.assertEqual(response.status_code, 202)
                command = {**body, **{name: str(value) for name, value in ids.items()}}
                digest = finance_digest(purpose, command)
                path, payload, _ = invoke.call_args.args
                self.assertEqual((path, payload), ("/internal/auth/step-up/consume", {
                    "access_token": TOKEN, "step_up_token": PROOF, "purpose": purpose, "audience": "finance",
                    "resource_id": resource, "action_digest": digest}))
                envelope = json.loads(peer.call_args.kwargs["payload"])
                self.assertEqual(peer.call_args.args[:2], ("finance", f"/internal/finance/{operation}"))
                self.assertEqual(envelope["data"], command)
                self.assertEqual(envelope["step_up"], {"account_id": ACTOR, "purpose": purpose,
                                                       "resource_id": resource, "action_digest": digest})

    def test_a_refused_proof_or_another_persons_proof_forwards_nothing(self, principal, invoke, peer):
        operation, _, ids, _, body = self.cases()[2]
        invoke.return_value = JsonResponse({"detail": "Step-up required"}, status=403)
        self.assertEqual(call({"POST": operation}, body=body, headers=self.headers(), **ids).status_code, 403)
        invoke.side_effect = None
        self.identity(invoke, account=str(uuid4()))
        self.assertEqual(call({"POST": operation}, body=body, headers=self.headers(), **ids).status_code, 403)
        self.identity(invoke, action_digest="b" * 64)  # Identity must echo exactly what was asked
        self.assertEqual(call({"POST": operation}, body=body, headers=self.headers(), **ids).status_code, 503)
        peer.assert_not_called()

    def test_identitys_signed_attestation_is_relayed_unchanged_and_a_malformed_one_forwards_nothing(
            self, principal, invoke, peer):
        """SEC-02 (ADR-SEC-002): the Gateway relays Identity's signature; Finance, not the Gateway, verifies it."""
        operation, purpose, ids, resource, body = self.cases()[2]
        attestation = {"v": 1, "key_id": "k1", "issued_at": "2026-12-19T12:00:00+00:00", "role": "administrator",
                       "mfa_verified": True, "signature": "s" * 86}
        self.identity(invoke, attestation=attestation)
        peer.return_value = Response(b'{"id":"x"}', status=202)
        self.assertEqual(call({"POST": operation}, body=body, headers=self.headers(), **ids).status_code, 202)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual(envelope["step_up"]["attestation"], attestation)
        peer.reset_mock()
        for bad in (dict(attestation, extra=1), dict(attestation, v=2), dict(attestation, mfa_verified="yes"),
                    dict(attestation, signature=""), "signature"):
            with self.subTest(bad):
                self.identity(invoke, attestation=bad)
                self.assertEqual(call({"POST": operation}, body=body, headers=self.headers(), **ids).status_code, 503)
        peer.assert_not_called()

    def test_a_malformed_resource_or_token_is_refused_before_identity(self, principal, invoke, peer):
        operation, _, _, _, body = self.cases()[0]
        for changed in ({"account_id": "not-a-uuid"}, {"account_id": self.SUBJECT.upper()}, {"account_id": None}):
            with self.subTest(changed):
                self.assertEqual(call({"POST": operation}, body={**body, **changed},
                                      headers=self.headers()).status_code, 400)
        self.assertEqual(call({"POST": operation}, body=body, headers=self.headers("short")).status_code, 400)
        invoke.assert_not_called()
        peer.assert_not_called()

    def test_the_body_cannot_name_another_object_than_the_path(self, principal, invoke, peer):
        self.assertEqual(call({"POST": "staff_period_close_request"}, body={"period_id": str(uuid4())},
                              headers=self.headers(), period_id=self.PERIOD).status_code, 400)
        invoke.assert_not_called()
        peer.assert_not_called()

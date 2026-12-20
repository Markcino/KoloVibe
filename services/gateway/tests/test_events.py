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
                             headers={"HTTP_IDEMPOTENCY_KEY": KEY}, organizer_id=organizer)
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
                  headers={"HTTP_IDEMPOTENCY_KEY": KEY}, organizer_id=organizer)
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
    def test_event_cancel_suspend_and_restore_without_a_proof_are_forwarded_unattested(self, actor, principal, peer):
        peer.return_value = Response(b'{"id":"x"}', status=202)
        event = uuid4()
        body = {"version": 2, "reason_code": "policy_breach"}
        headers = {"HTTP_IDEMPOTENCY_KEY": KEY}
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

    def test_ticket_and_checkin_routes_open_only_with_their_own_flag(self):
        tickets = {"ticket_list", "ticket_get", "ticket_credential", "ticket_credential_reissue"}
        checkin = {"checkin_staff_assign", "checkin_staff_remove", "checkin", "checkin_summary"}

        def routed(flags):
            with override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset(flags)):
                return {name for pattern in event_routes.patterns()
                        for name in pattern.default_args["operations"].values()}

        self.assertEqual(routed(set()), set())
        self.assertTrue(tickets <= routed({"event_checkout"}))
        self.assertFalse(checkin & routed({"event_checkout", "event_discovery", "event_admin"}))
        self.assertTrue(checkin <= routed({"event_organizer"}))
        self.assertFalse(tickets & routed({"event_organizer", "event_discovery", "event_admin"}))
        # Issue 320: staff revocation is an administration route only; a buyer route never reaches it.
        self.assertIn("ticket_revoke", routed({"event_admin"}))
        self.assertNotIn("ticket_revoke", routed({"event_checkout", "event_organizer", "event_discovery"}))

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_tickets_are_read_by_the_session_account_with_only_the_path_id(self, actor, peer):
        peer.return_value = Response(b'{"ticket_id":"t","event_id":"e","credential":"c","expires_at":"x"}')
        ticket = uuid4()
        for operation in ("ticket_get", "ticket_credential"):
            response = self.call({"GET": operation}, method="GET", ticket_id=ticket)
            self.assertEqual(response.status_code, 200, operation)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(peer.call_args.args[:2], ("events", f"/internal/events/{operation}"))
            envelope = json.loads(peer.call_args.kwargs["payload"])
            self.assertEqual((envelope["actor_id"], envelope["mfa_verified"], envelope["data"]),
                             (ACTOR, False, {"ticket_id": str(ticket)}))
            self.assertIs(actor.call_args.kwargs["require_verified_email"], False)
        self.call({"GET": "ticket_list"}, method="GET", query="?limit=5")
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["data"], {"limit": "5"})
        peer.reset_mock()
        for case in [dict(operations={"GET": "ticket_list"}, method="GET", query="?account_id=" + str(uuid4())),
                     dict(operations={"GET": "ticket_get"}, method="GET", query="?ticket_id=" + str(uuid4()),
                          ticket_id=ticket),
                     dict(operations={"GET": "ticket_credential"}, method="GET", body={"x": 1}, ticket_id=ticket)]:
            self.assertEqual(self.call(**case).status_code, 400, case)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    def test_ticket_and_checkin_routes_refuse_anonymous_callers_before_events(self, peer):
        ids = {"event_id": uuid4()}
        for operations, method, extra in [({"GET": "ticket_list"}, "GET", {}),
                                          ({"GET": "ticket_credential"}, "GET", {"ticket_id": uuid4()}),
                                          ({"POST": "checkin"}, "POST", ids),
                                          ({"GET": "checkin_summary"}, "GET", ids),
                                          ({"DELETE": "checkin_staff_remove"}, "DELETE",
                                           {**ids, "organizer_id": uuid4()})]:
            self.assertEqual(self.call(operations, method=method, **extra).status_code, 401, operations)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "creator"))
    def test_checkin_staff_are_assigned_in_the_body_and_removed_by_query(self, actor, peer):
        organizer, event, member = uuid4(), uuid4(), str(uuid4())
        ids = {"organizer_id": organizer, "event_id": event}
        path_ids = {"organizer_id": str(organizer), "event_id": str(event)}
        peer.return_value = Response(b'{"id":"m"}', status=202)
        response = self.call({"POST": "checkin_staff_assign"}, body={"account_id": member},
                             headers={"HTTP_IDEMPOTENCY_KEY": KEY}, **ids)
        self.assertEqual(response.status_code, 202)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["idempotency_key"], envelope["data"]), (KEY, {"account_id": member, **path_ids}))
        peer.return_value = Response(b"", status=204)
        response = self.call({"DELETE": "checkin_staff_remove"}, method="DELETE", query="?account_id=" + member,
                             headers={"HTTP_IDEMPOTENCY_KEY": KEY}, **ids)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(peer.call_args.args[:2], ("events", "/internal/events/checkin_staff_remove"))
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["data"], {"account_id": member, **path_ids})
        peer.reset_mock()
        for case in [dict(method="DELETE", body={"account_id": member}),  # a DELETE carries no body
                     dict(method="DELETE", query=f"?account_id={member}&account_id={member}"),
                     dict(method="DELETE", query=f"?account_id={member}&role=manager"),
                     dict(method="DELETE", query=f"?account_id={member}&event_id={uuid4()}")]:
            self.assertEqual(self.call({"DELETE": "checkin_staff_remove"}, headers={"HTTP_IDEMPOTENCY_KEY": KEY},
                                       **case, **ids).status_code, 400, case)
        self.assertEqual(self.call({"POST": "checkin_staff_assign"}, body={"account_id": member,
                                                                           "organizer_id": str(uuid4())},
                                   headers={"HTTP_IDEMPOTENCY_KEY": KEY}, **ids).status_code, 400)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_a_scan_forwards_the_credential_for_the_path_event_and_returns_the_answer(self, actor, peer):
        answer = {"result": "already_admitted", "admitted_at": "2026-12-03T10:00:00+00:00", "gate": "north",
                  "ticket_type": {"id": str(uuid4()), "name": "General"}}
        peer.return_value = Response(json.dumps(answer).encode(), status=202)
        event = uuid4()
        response = self.call({"POST": "checkin"}, body={"credential": "v1.abc", "gate": "north"},
                             headers={"HTTP_IDEMPOTENCY_KEY": KEY}, event_id=event)
        self.assertEqual((response.status_code, json.loads(response.content)), (202, answer))
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["role"], envelope["mfa_verified"], envelope["step_up"], envelope["data"]),
                         ("viewer", False, None, {"credential": "v1.abc", "gate": "north", "event_id": str(event)}))
        self.assertIs(actor.call_args.kwargs["require_verified_email"], False)
        peer.return_value = Response(b'{"as_of":"x","counts":{}}')
        self.assertEqual(self.call({"GET": "checkin_summary"}, method="GET", event_id=event).status_code, 200)
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["data"], {"event_id": str(event)})
        peer.reset_mock()
        other = str(uuid4())
        for case in [dict(operations={"POST": "checkin"}, body={"credential": "c", "event_id": other}),
                     dict(operations={"GET": "checkin_summary"}, method="GET", query="?event_id=" + other),
                     dict(operations={"POST": "checkin"}, body=["c"])]:
            self.assertEqual(self.call(headers={"HTTP_IDEMPOTENCY_KEY": KEY}, event_id=event, **case).status_code,
                             400, case)
        peer.assert_not_called()

    def test_unsupported_methods_answer_json_405(self):
        response = self.call({"GET": "organizer_get"}, method="PUT")
        self.assertEqual((response.status_code, response["Allow"]), (405, "GET"))


TOKEN = "s" * 43
PROOF = "p" * 64


def events_digest(operation_id, command):
    """DOC-205 / Events step_up.action_digest, written out independently of the Gateway helper."""
    import hashlib
    canonical = json.dumps({"operation": operation_id, "command": command}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


@patch("service.business.signed_internal_request")
@patch("service.events._invoke")
@patch("service.events.principal", return_value=(ACTOR, "moderator"))
class EventsStepUpAttestationTests(SimpleTestCase):
    """Issues 319 and 320: the Gateway attests Identity proofs bound to the exact Events operation, object and command."""
    call = EventsGatewayTests.call
    CASES = (
        ("ticket_revoke", "p2_post_admin_tickets_id_revoke", "ticket_id",
         {"version": 1, "reason_code": "fraud_signal"}),
        ("refund_review_claim", "p2_post_admin_refunds_id_claim", "refund_id", {"version": 2}),
        ("refund_review_decide", "p2_post_admin_refunds_id_decision", "refund_id",
         {"outcome": "approve", "reason_code": "policy_met", "policy_version": "v1", "version": 3}),
    )

    def headers(self, proof=PROOF):
        return {"HTTP_IDEMPOTENCY_KEY": KEY, "HTTP_AUTHORIZATION": f"Bearer {TOKEN}", "HTTP_X_STEP_UP_TOKEN": proof}

    def identity(self, invoke, *, account=ACTOR, **override):
        def answer(path, payload, ok):
            body = {"account_id": account, "purpose": payload["purpose"], "resource_id": payload["resource_id"],
                    "action_digest": payload["action_digest"], **override}
            return JsonResponse(body)
        invoke.side_effect = answer

    def test_a_proof_is_consumed_for_this_operation_object_and_command_and_attested(self, principal, invoke, peer):
        self.identity(invoke)
        peer.return_value = Response(b'{"id":"x"}', status=202)
        for operation, purpose, field, body in self.CASES:
            with self.subTest(operation):
                target = uuid4()
                response = self.call({"POST": operation}, body=body, headers=self.headers(), **{field: target})
                self.assertEqual(response.status_code, 202)
                command = {**body, field: str(target)}
                digest = events_digest(purpose, command)
                path, payload, ok = invoke.call_args.args
                self.assertEqual(path, "/internal/auth/step-up/consume")
                self.assertEqual(payload, {"access_token": TOKEN, "step_up_token": PROOF, "purpose": purpose,
                                           "audience": "events", "resource_id": str(target), "action_digest": digest})
                envelope = json.loads(peer.call_args.kwargs["payload"])
                self.assertEqual(peer.call_args.args[1], f"/internal/events/{operation}")
                self.assertEqual(envelope["data"], command)
                self.assertEqual(envelope["step_up"], {"purpose": purpose, "resource_id": str(target),
                                                       "action_digest": digest})
                self.assertEqual(principal.call_args.kwargs, {"require_verified_email": True})

    def test_the_digest_binds_the_exact_command(self, principal, invoke, peer):
        self.identity(invoke)
        peer.return_value = Response(b'{"id":"x"}', status=202)
        ticket = uuid4()
        digests = set()
        for body in ({"version": 1, "reason_code": "fraud_signal"}, {"version": 2, "reason_code": "fraud_signal"},
                     {"version": 1, "reason_code": "policy_breach"}):
            self.call({"POST": "ticket_revoke"}, body=body, headers=self.headers(), ticket_id=ticket)
            digests.add(invoke.call_args.args[1]["action_digest"])
        self.assertEqual(len(digests), 3)

    def test_identity_refusal_replay_or_a_foreign_proof_forwards_nothing(self, principal, invoke, peer):
        refund = uuid4()
        body = {"version": 2}
        invoke.side_effect = None
        invoke.return_value = JsonResponse({"detail": "Step-up required"}, status=403)  # used, expired, other binding
        response = self.call({"POST": "refund_review_claim"}, body=body, headers=self.headers(), refund_id=refund)
        self.assertEqual((response.status_code, json.loads(response.content)), (403, {"detail": "Step-up required"}))
        invoke.return_value = JsonResponse({"detail": "Invalid session"}, status=401)
        self.assertEqual(self.call({"POST": "refund_review_claim"}, body=body, headers=self.headers(),
                                   refund_id=refund).status_code, 401)
        invoke.return_value = JsonResponse({"detail": "x"}, status=500)
        self.assertEqual(self.call({"POST": "refund_review_claim"}, body=body, headers=self.headers(),
                                   refund_id=refund).status_code, 503)
        self.identity(invoke, account=str(uuid4()))  # a proof of another person
        self.assertEqual(self.call({"POST": "refund_review_claim"}, body=body, headers=self.headers(),
                                   refund_id=refund).status_code, 403)
        for override in ({"resource_id": str(uuid4())}, {"action_digest": "0" * 64}, {"purpose": "p2_other"},
                         {"extra": True}, {"account_id": "not-a-uuid"}):
            with self.subTest(override=override):
                self.identity(invoke, **override)
                self.assertEqual(self.call({"POST": "refund_review_claim"}, body=body, headers=self.headers(),
                                           refund_id=refund).status_code, 503)
        peer.assert_not_called()

    def test_a_malformed_proof_or_a_missing_bearer_is_refused_before_identity(self, principal, invoke, peer):
        ticket = uuid4()
        body = {"version": 1, "reason_code": "fraud_signal"}
        for proof in ("short", "x" * 129):
            self.assertEqual(self.call({"POST": "ticket_revoke"}, body=body, headers=self.headers(proof),
                                       ticket_id=ticket).status_code, 400)
        headers = self.headers()
        del headers["HTTP_AUTHORIZATION"]
        self.assertEqual(self.call({"POST": "ticket_revoke"}, body=body, headers=headers,
                                   ticket_id=ticket).status_code, 401)
        principal.return_value = JsonResponse({"detail": "Forbidden"}, status=403)  # not MFA staff: nothing consumed
        self.assertEqual(self.call({"POST": "ticket_revoke"}, body=body, headers=self.headers(),
                                   ticket_id=ticket).status_code, 403)
        invoke.assert_not_called()
        peer.assert_not_called()

    def test_without_a_proof_events_decides_and_other_operations_never_forward_one(self, principal, invoke, peer):
        peer.return_value = Response(b'{"detail":"Step-up authentication is required","code":"step_up_required"}')
        headers = self.headers()
        del headers["HTTP_X_STEP_UP_TOKEN"]
        self.call({"POST": "ticket_revoke"}, body={"version": 1, "reason_code": "fraud_signal"}, headers=headers,
                  ticket_id=uuid4())
        self.assertIsNone(json.loads(peer.call_args.kwargs["payload"])["step_up"])
        peer.return_value = Response(b'{"id":"x"}', status=202)
        self.call({"POST": "event_review_claim"}, body={"version": 1}, headers=self.headers(), revision_id=uuid4())
        self.assertIsNone(json.loads(peer.call_args.kwargs["payload"])["step_up"])
        invoke.assert_not_called()


class EventsRefundRouteTests(SimpleTestCase):
    """Issue 319: refund routes open only with their own closed capability and carry only path ids."""
    call = EventsGatewayTests.call
    BUYER = {"refund_request", "refund_get", "event_refund_terms_set"}
    STAFF = {"refund_review_queue", "refund_review_case", "refund_review_claim", "refund_review_decide",
             "ticket_staff_get"}

    def routed(self, flags):
        with override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset(flags)):
            return {name for pattern in event_routes.patterns()
                    for name in pattern.default_args["operations"].values()}

    def test_refund_routes_open_only_with_their_own_flag(self):
        self.assertEqual(self.routed(set()), set())
        self.assertTrue(self.BUYER <= self.routed({"event_checkout"}))
        self.assertFalse(self.STAFF & self.routed({"event_checkout", "event_organizer", "event_discovery"}))
        self.assertTrue(self.STAFF <= self.routed({"event_admin"}))
        self.assertFalse(self.BUYER & self.routed({"event_admin", "event_organizer", "event_discovery"}))

    @override_settings(ENVIRONMENT="staging")
    def test_no_default_staging_capability_opens_them(self):
        from django.conf import settings
        self.assertFalse((self.BUYER | self.STAFF) & self.routed(getattr(settings, "STAGING_CAPABILITIES", set())))

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_buyer_refund_and_terms_carry_the_session_actor_and_only_path_ids(self, actor, peer):
        peer.return_value = Response(b'{"id":"x"}', status=202)
        order, ticket = uuid4(), str(uuid4())
        body = {"ticket_ids": [ticket], "reason_code": "cannot_attend"}
        self.assertEqual(self.call({"POST": "refund_request"}, body=body, headers={"HTTP_IDEMPOTENCY_KEY": KEY},
                                   order_id=order).status_code, 202)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["actor_id"], envelope["step_up"], envelope["data"]),
                         (ACTOR, None, {**body, "order_id": str(order)}))
        self.assertEqual(self.call({"POST": "refund_request"}, body={**body, "order_id": str(uuid4())},
                                   headers={"HTTP_IDEMPOTENCY_KEY": KEY}, order_id=order).status_code, 400)
        organizer, event = uuid4(), uuid4()
        self.call({"PUT": "event_refund_terms_set"}, method="PUT", body={"policy": "no_refund"},
                  headers={"HTTP_IDEMPOTENCY_KEY": KEY, "HTTP_X_STEP_UP_TOKEN": "t" * 40},
                  organizer_id=organizer, event_id=event)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual(peer.call_args.args[1], "/internal/events/event_refund_terms_set")
        self.assertEqual((envelope["step_up"], envelope["data"]),
                         (None, {"policy": "no_refund", "organizer_id": str(organizer), "event_id": str(event)}))
        self.assertEqual(self.call({"PUT": "event_refund_terms_set"}, body={"policy": "no_refund"},
                                   organizer_id=organizer, event_id=event).status_code, 405)

    @patch("service.business.signed_internal_request")
    @patch("service.events.principal")
    def test_staff_refund_and_ticket_reads_need_mfa_staff_with_a_verified_email(self, principal, peer):
        principal.return_value = JsonResponse({"detail": "Forbidden"}, status=403)
        for operation, ids in (("refund_review_queue", {}), ("refund_review_case", {"refund_id": uuid4()}),
                               ("ticket_staff_get", {"ticket_id": uuid4()})):
            self.assertEqual(self.call({"GET": operation}, method="GET", **ids).status_code, 403, operation)
        peer.assert_not_called()
        principal.return_value = (ACTOR, "moderator")
        peer.return_value = Response(b'{"id":"t","version":3}')
        ticket = uuid4()
        self.assertEqual(self.call({"GET": "ticket_staff_get"}, method="GET", ticket_id=ticket).status_code, 200)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["mfa_verified"], envelope["email_verified"], envelope["data"]),
                         (True, True, {"ticket_id": str(ticket)}))
        self.assertEqual(principal.call_args.kwargs, {"require_verified_email": True})
        self.assertEqual(self.call({"GET": "refund_review_queue"}, method="GET", query="?sort=x").status_code, 400)


@patch("service.business.signed_internal_request")
@patch("service.events._invoke")
@patch("service.events.principal")
@patch("service.events.authenticated_actor", return_value=(ACTOR, "creator"))
class EventsStepUpCoverageTests(SimpleTestCase):
    """Audit BE-01 and BE-05: every routed Events operation that requires a proof has its proof attested, bound to
    the purpose, the object and the exact command Events checks (services/events/service/*.py step_up.require)."""
    call = EventsGatewayTests.call
    headers = EventsStepUpAttestationTests.headers
    identity = EventsStepUpAttestationTests.identity
    VERSIONED = {"version": 2, "reason_code": "policy_breach"}
    # operation -> (method, purpose, the path id that is the proof's resource or None, every path id, body)
    CASES = {
        "member_update": ("PATCH", "p2_patch_organizers_id_members_member", "organizer_id",
                          ("organizer_id", "member_id"), {"role": "manager", "version": 1}),
        "member_remove": ("DELETE", "p2_delete_organizers_id_members_member", "organizer_id",
                          ("organizer_id", "member_id"), None),
        "organizer_close": ("POST", "p2_post_organizers_id_close", "organizer_id", ("organizer_id",), {"version": 1}),
        "event_cancel": ("POST", "p2_post_organizers_id_events_event_cancel", "event_id",
                         ("organizer_id", "event_id"), VERSIONED),
        "organizer_restrict": ("POST", "p2_post_admin_organizers_id_restrict", "organizer_id", ("organizer_id",),
                               VERSIONED),
        "organizer_suspend": ("POST", "p2_post_admin_organizers_id_suspend", "organizer_id", ("organizer_id",),
                              VERSIONED),
        "organizer_restore": ("POST", "p2_post_admin_organizers_id_restore", "organizer_id", ("organizer_id",),
                              VERSIONED),
        "event_suspend": ("POST", "p2_post_admin_events_id_suspend", "event_id", ("event_id",), VERSIONED),
        "event_restore": ("POST", "p2_post_admin_events_id_restore", "event_id", ("event_id",), VERSIONED),
        "event_staff_cancel": ("POST", "p2_post_admin_events_id_cancel", "event_id", ("event_id",), VERSIONED),
        "grant_list": ("GET", "p2_get_admin_event_grants", None, (), None),
        "grant_create": ("POST", "p2_post_admin_event_grants", None, (),
                         {"account_id": str(uuid4()), "grant": "refund_review", "reason_code": "staffing"}),
        "grant_revoke": ("DELETE", "p2_delete_admin_event_grants_id", "grant_id", ("grant_id",), None),
        "ticket_revoke": ("POST", "p2_post_admin_tickets_id_revoke", "ticket_id", ("ticket_id",),
                          {"version": 1, "reason_code": "fraud_signal"}),
        "refund_review_claim": ("POST", "p2_post_admin_refunds_id_claim", "refund_id", ("refund_id",),
                                {"version": 2}),
        "refund_review_decide": ("POST", "p2_post_admin_refunds_id_decision", "refund_id", ("refund_id",),
                                 {"outcome": "approve", "reason_code": "policy_met", "policy_version": "v1",
                                  "version": 3}),
        "dispute_review_decide": ("POST", "p2_post_admin_disputes_id_decision", "dispute_id", ("dispute_id",),
                                  {"outcome": "dismiss", "policy_version": "v1", "version": 2}),
    }

    def test_the_table_covers_exactly_the_events_step_up_operations(self, actor, principal, invoke, peer):
        from service.events import STEP_UP
        self.assertEqual(set(STEP_UP), set(self.CASES))
        self.assertEqual({op: STEP_UP[op] for op in STEP_UP},
                         {op: (case[1], case[2]) for op, case in self.CASES.items()})
        self.assertEqual(len(STEP_UP), 17)
        self.assertTrue(set(STEP_UP) <= set(OPERATIONS))

    def run_case(self, operation, principal, invoke, peer):
        method, purpose, resource_field, path_ids, body = self.CASES[operation]
        who = OPERATIONS[operation][0]
        principal.return_value = (ACTOR, "administrator" if who in ("administrator", "staff") else "moderator")
        ids = {name: uuid4() for name in path_ids}
        response = self.call({method: operation}, method=method, body=body, headers=self.headers(), **ids)
        command = {**(body or {}), **{name: str(value) for name, value in ids.items()}}
        return response, command, purpose, (None if resource_field is None else str(ids[resource_field]))

    def test_each_proof_is_consumed_for_its_operation_object_and_command_and_attested(self, actor, principal,
                                                                                       invoke, peer):
        self.identity(invoke)
        peer.return_value = Response(b'{"id":"x"}', status=202)
        for operation in self.CASES:
            with self.subTest(operation):
                invoke.reset_mock()
                peer.reset_mock()
                response, command, purpose, resource = self.run_case(operation, principal, invoke, peer)
                self.assertEqual(response.status_code, 202)
                digest = events_digest(purpose, command)
                path, payload, _ = invoke.call_args.args
                self.assertEqual(path, "/internal/auth/step-up/consume")
                self.assertEqual(payload, {"access_token": TOKEN, "step_up_token": PROOF, "purpose": purpose,
                                           "audience": "events", "resource_id": resource, "action_digest": digest})
                envelope = json.loads(peer.call_args.kwargs["payload"])
                self.assertEqual(peer.call_args.args[1], f"/internal/events/{operation}")
                self.assertEqual(envelope["data"], command)
                self.assertEqual(envelope["actor_id"], ACTOR)
                self.assertEqual(envelope["step_up"], {"purpose": purpose, "resource_id": resource,
                                                       "action_digest": digest})

    def test_a_refused_or_foreign_proof_forwards_nothing_for_any_operation(self, actor, principal, invoke, peer):
        for operation in self.CASES:
            with self.subTest(operation):
                invoke.side_effect = None
                invoke.return_value = JsonResponse({"detail": "Step-up required"}, status=403)
                self.assertEqual(self.run_case(operation, principal, invoke, peer)[0].status_code, 403)
                self.identity(invoke, account=str(uuid4()))  # another person's proof
                self.assertEqual(self.run_case(operation, principal, invoke, peer)[0].status_code, 403)
                self.identity(invoke, purpose="p2_post_admin_tickets_id_revoke" if operation != "ticket_revoke"
                              else "p2_post_admin_refunds_id_claim")  # Identity named another purpose
                self.assertEqual(self.run_case(operation, principal, invoke, peer)[0].status_code, 503)
        peer.assert_not_called()

    def test_a_resourceless_proof_cannot_be_answered_with_a_resource(self, actor, principal, invoke, peer):
        self.identity(invoke, resource_id=str(uuid4()))
        for operation in ("grant_list", "grant_create"):
            self.assertEqual(self.run_case(operation, principal, invoke, peer)[0].status_code, 503, operation)
        peer.assert_not_called()

    def test_grant_proofs_are_consumed_only_for_mfa_administrators(self, actor, principal, invoke, peer):
        principal.return_value = (ACTOR, "moderator")
        for operation in ("grant_list", "grant_create", "grant_revoke"):
            method, _, _, path_ids, body = self.CASES[operation]
            ids = {name: uuid4() for name in path_ids}
            self.assertEqual(self.call({method: operation}, method=method, body=body, headers=self.headers(),
                                       **ids).status_code, 403, operation)
        invoke.assert_not_called()
        peer.assert_not_called()


class EventsDisputeAndTermsRouteTests(SimpleTestCase):
    """Audit BE-05 and BE-20 / MB-07: dispute and refund-terms routes, each behind its own closed capability."""
    call = EventsGatewayTests.call
    BUYER = {"event_refund_terms_get", "ticket_dispute_open", "ticket_dispute_list"}
    STAFF = {"dispute_review_queue", "dispute_review_case", "dispute_review_claim", "dispute_review_decide"}
    routed = EventsRefundRouteTests.routed

    def test_routes_open_only_with_their_own_flag(self):
        self.assertEqual(self.routed(set()), set())
        self.assertTrue(self.BUYER <= self.routed({"event_checkout"}))
        self.assertFalse(self.STAFF & self.routed({"event_checkout", "event_organizer", "event_discovery"}))
        self.assertTrue(self.STAFF <= self.routed({"event_admin"}))
        self.assertFalse(self.BUYER & self.routed({"event_admin", "event_organizer", "event_discovery"}))

    def test_the_paths_are_the_ones_the_app_and_doc_205_name(self):
        with override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset({"event_checkout",
                                                                                     "event_admin"})):
            routes = {str(p.pattern): p.default_args["operations"] for p in event_routes.patterns()}
        self.assertEqual(routes["api/v1/events/<uuid:event_id>/refund-terms"], {"GET": "event_refund_terms_get"})
        self.assertEqual(routes["api/v1/tickets/<uuid:ticket_id>/disputes"], {"POST": "ticket_dispute_open"})
        self.assertEqual(routes["api/v1/ticket-disputes"], {"GET": "ticket_dispute_list"})
        self.assertEqual(routes["api/v1/admin/disputes"], {"GET": "dispute_review_queue"})
        self.assertEqual(routes["api/v1/admin/disputes/<uuid:dispute_id>/decision"],
                         {"POST": "dispute_review_decide"})

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(ACTOR, "viewer"))
    def test_buyer_reads_and_dispute_open_carry_the_session_actor_and_only_path_ids(self, actor, peer):
        peer.return_value = Response(b'{"event_id":"x","policy":"no_refund","version":1}')
        event = uuid4()
        self.assertEqual(self.call({"GET": "event_refund_terms_get"}, method="GET", event_id=event).status_code, 200)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((peer.call_args.args[1], envelope["actor_id"], envelope["step_up"], envelope["data"]),
                         ("/internal/events/event_refund_terms_get", ACTOR, None, {"event_id": str(event)}))
        self.assertEqual(self.call({"GET": "event_refund_terms_get"}, method="GET", query="?x=1",
                                   event_id=event).status_code, 400)
        ticket = uuid4()
        peer.return_value = Response(b'{"id":"x"}', status=202)
        self.assertEqual(self.call({"POST": "ticket_dispute_open"}, body={"reason_code": "not_admitted"},
                                   headers={"HTTP_IDEMPOTENCY_KEY": KEY}, ticket_id=ticket).status_code, 202)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual(envelope["data"], {"reason_code": "not_admitted", "ticket_id": str(ticket)})
        self.assertEqual(self.call({"POST": "ticket_dispute_open"}, body={"ticket_id": str(uuid4())},
                                   ticket_id=ticket).status_code, 400)
        peer.return_value = Response(b'{"items":[],"next_cursor":null}')
        self.assertEqual(self.call({"GET": "ticket_dispute_list"}, method="GET", query="?limit=5").status_code, 200)
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["data"], {"limit": "5"})

    @patch("service.business.signed_internal_request")
    def test_buyer_routes_refuse_anonymous_callers_before_events(self, peer):
        self.assertEqual(self.call({"GET": "event_refund_terms_get"}, method="GET", event_id=uuid4()).status_code,
                         401)
        self.assertEqual(self.call({"GET": "ticket_dispute_list"}, method="GET").status_code, 401)
        peer.assert_not_called()

    @patch("service.business.signed_internal_request")
    @patch("service.events.principal")
    def test_staff_dispute_routes_need_mfa_staff_with_a_verified_email(self, principal, peer):
        principal.return_value = JsonResponse({"detail": "Forbidden"}, status=403)
        for operation, ids in (("dispute_review_queue", {}), ("dispute_review_case", {"dispute_id": uuid4()})):
            self.assertEqual(self.call({"GET": operation}, method="GET", **ids).status_code, 403, operation)
        peer.assert_not_called()
        principal.return_value = (ACTOR, "moderator")
        peer.return_value = Response(b'{"items":[],"next_cursor":null}')
        self.assertEqual(self.call({"GET": "dispute_review_queue"}, method="GET",
                                   query="?assignment=unclaimed").status_code, 200)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["mfa_verified"], envelope["email_verified"], envelope["data"]),
                         (True, True, {"assignment": "unclaimed"}))
        self.assertEqual(principal.call_args.kwargs, {"require_verified_email": True})
        dispute = uuid4()
        peer.return_value = Response(b'{"id":"x"}', status=202)
        self.call({"POST": "dispute_review_claim"}, body={"version": 1}, headers={"HTTP_IDEMPOTENCY_KEY": KEY},
                  dispute_id=dispute)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["step_up"], envelope["data"]), (None, {"version": 1, "dispute_id": str(dispute)}))


class CheckinAssignmentRouteTests(SimpleTestCase):
    """A check-in-only member lists the events they are assigned to: the session account only, organizer flag."""

    def test_the_route_opens_with_the_organizer_flag_only(self):
        def routed(flags):
            with override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset(flags)):
                return {str(p.pattern): p.default_args["operations"] for p in event_routes.patterns()}

        self.assertEqual(routed({"event_organizer"})["api/v1/checkin/assignments"],
                         {"GET": "checkin_assignment_list_mine"})
        self.assertNotIn("api/v1/checkin/assignments", routed({"event_admin", "event_checkout"}))

    @patch("service.business.signed_internal_request")
    @patch("service.events.authenticated_actor", return_value=(str(uuid4()), "viewer"))
    def test_only_the_page_is_forwarded_and_the_actor_comes_from_the_session(self, actor, peer):
        peer.return_value = _Response(b'{"items":[],"next_cursor":null}')
        request = RequestFactory().get("/api/v1/checkin/assignments?limit=10")
        self.assertEqual(events_endpoint(request, {"GET": "checkin_assignment_list_mine"}).status_code, 200)
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual((envelope["actor_id"], envelope["data"]), (actor.return_value[0], {"limit": "10"}))
        peer.reset_mock()
        request = RequestFactory().get("/api/v1/checkin/assignments?account_id=" + str(uuid4()))
        self.assertEqual(events_endpoint(request, {"GET": "checkin_assignment_list_mine"}).status_code, 400)
        peer.assert_not_called()

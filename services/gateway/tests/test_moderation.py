import json
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch
from uuid import uuid4

from django.http import JsonResponse
from django.test import RequestFactory, SimpleTestCase

from service.moderation import moderation_endpoint
from .test_videos import Response
from .test_accounts import Response as StatusResponse


class ModerationGatewayTests(SimpleTestCase):
    @patch("service.moderation.signed_internal_request")
    def test_anonymous_requests_do_not_reach_moderation(self, peer):
        request = RequestFactory().get("/moderation/reports")
        self.assertEqual(moderation_endpoint(request, "reports").status_code, 401)
        peer.assert_not_called()

    @patch("service.moderation.signed_internal_request")
    @patch("service.moderation.creator_ownership")
    @patch("service.moderation.authenticated_actor")
    def test_appeal_uses_creator_identity_from_signed_ownership_lookup(self, actor, ownership, peer):
        account, creator, video = (str(uuid4()) for _ in range(3))
        actor.return_value = (account, "viewer")
        ownership.return_value = JsonResponse({"creator_id": creator})
        peer.return_value = Response(json.dumps({
            "id": str(uuid4()), "video_id": video, "status": "open", "created_at": "2026-11-10T20:00:00Z",
        }).encode())
        request = RequestFactory().post("/appeal", {"reason": "Rights evidence supplied."},
                                        content_type="application/json")
        response = moderation_endpoint(request, "appeal", target_id=video)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        ownership.assert_called_once_with(account, "viewer")
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"]), {
            "actor_id": account, "role": "viewer",
            "data": {"reason": "Rights evidence supplied.", "video_id": video, "creator_id": creator},
        })

    @patch("service.moderation.signed_internal_request")
    @patch("service.moderation.authenticated_actor")
    def test_own_status_reads_forward_only_authenticated_account(self, actor, peer):
        account, record, video = (str(uuid4()) for _ in range(3))
        actor.return_value = (account, "viewer")
        item = {"id": record, "video_id": video, "status": "open", "created_at": "2026-11-10T20:00:00Z",
                "reason": "spam", "details": "Private report details"}
        peer.return_value = Response(json.dumps({"items": [item], "next_cursor": None}).encode())
        request = RequestFactory().get("/api/v1/me/reports", {"cursor": str(uuid4())})
        response = moderation_endpoint(request, "own_reports")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["items"], [item])
        envelope = json.loads(peer.call_args.kwargs["payload"])
        self.assertEqual(envelope["actor_id"], account)
        self.assertEqual(envelope["role"], "viewer")
        self.assertEqual(set(envelope["data"]), {"cursor"})
        self.assertEqual(peer.call_args.args[0], "moderation")
        self.assertEqual(peer.call_args.args[1], "/internal/moderation/own_reports")

        peer.return_value = Response(json.dumps(item).encode())
        detail = moderation_endpoint(RequestFactory().get(f"/api/v1/me/reports/{record}"),
                                     "own_report", target_id=record)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"])["data"], {"target_id": record})

    @patch("service.moderation.signed_internal_request")
    @patch("service.moderation.authenticated_actor")
    def test_own_status_reads_reject_client_scoping_and_bad_cursor(self, actor, peer):
        actor.return_value = (str(uuid4()), "viewer")
        self.assertEqual(moderation_endpoint(RequestFactory().get("/me/reports", {"account_id": str(uuid4())}),
                                             "own_reports").status_code, 400)
        self.assertEqual(moderation_endpoint(RequestFactory().get("/me/appeals", {"cursor": "bad"}),
                                             "own_appeals").status_code, 400)
        self.assertEqual(moderation_endpoint(RequestFactory().get("/me/reports/id", {"account_id": str(uuid4())}),
                                             "own_report", target_id=str(uuid4())).status_code, 400)
        peer.assert_not_called()


class CommentModerationGatewayTests(SimpleTestCase):
    """FP-CM reviewer surfaces on the existing moderation routes."""

    def setUp(self):
        self.reviewer = str(uuid4())
        for target, value in (("service.moderation.authenticated_actor", (self.reviewer, "moderator")),
                              ("service.standing.identity_context", {"account_id": self.reviewer,
                                                                    "account_status": "active",
                                                                    "mfa_verified": True, "email_verified": True})):
            patcher = patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch("service.moderation.signed_internal_request")
        self.peer = patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_comment_queue_is_a_target_type_filter_and_its_items_are_checked(self):
        report, comment, video = str(uuid4()), str(uuid4()), str(uuid4())
        item = {"id": report, "target": {"type": "comment", "id": comment}, "video_id": video, "status": "open",
                "created_at": "2026-12-02T00:00:00+00:00", "reason": "spam", "details": ""}
        self.peer.return_value = StatusResponse(200, json.dumps({"items": [item], "next_cursor": None}).encode())
        response = moderation_endpoint(RequestFactory().get("/api/v1/moderation/reports",
                                                            {"target_type": "comment"}), "reports")
        self.assertEqual((response.status_code, json.loads(response.content)["items"]), (200, [item]))
        self.assertEqual(self.peer.call_args.args[1], "/internal/moderation/comment_reports")
        for query in ({"target_type": "video"}, {"target_type": "comment", "other": "1"}):
            self.assertEqual(moderation_endpoint(RequestFactory().get("/x", query), "reports").status_code, 400)
        self.peer.return_value = StatusResponse(200, json.dumps({"items": [{**item, "author_account_id": video}],
                                                           "next_cursor": None}).encode())
        self.assertEqual(moderation_endpoint(RequestFactory().get("/x", {"target_type": "comment"}),
                                             "reports").status_code, 503)
        # Without target_type the legacy video queue is unchanged.
        self.peer.return_value = StatusResponse(200, json.dumps({"items": [], "next_cursor": None}).encode())
        moderation_endpoint(RequestFactory().get("/x"), "reports")
        self.assertEqual(self.peer.call_args.args[1], "/internal/moderation/reports")

    def test_queue_status_is_forwarded_for_comment_and_legacy_targets(self):
        cursor = str(uuid4())
        self.peer.return_value = StatusResponse(200, json.dumps({"items": [], "next_cursor": None}).encode())
        with patch("service.moderation.enabled", return_value=True):
            for operation, status in (("reports", "resolved"), ("appeals", "denied")):
                for comment in (True, False):
                    with self.subTest(operation=operation, comment=comment):
                        query = {"status": status, "cursor": cursor}
                        if comment:
                            query["target_type"] = "comment"
                        response = moderation_endpoint(RequestFactory().get("/x", query), operation)
                        self.assertEqual(response.status_code, 200)
                        target = "comment_" + operation if comment else operation
                        self.assertEqual(self.peer.call_args.args[1], f"/internal/moderation/{target}")
                        self.assertEqual(json.loads(self.peer.call_args.kwargs["payload"])["data"],
                                         {"cursor": cursor, "status": status})

    def test_unassigned_comment_queues_return_a_refusal_instead_of_an_outage(self):
        request = RequestFactory().get("/x", {"target_type": "comment"})
        for operation in ("reports", "appeals"):
            for code, status in (("assignment_required", 403), ("unexpected", 503)):
                with self.subTest(operation=operation, code=code):
                    body = json.dumps({"detail": "Peer text", "code": code}).encode()
                    self.peer.side_effect = HTTPError("https://moderation.invalid", 403, "", {}, BytesIO(body))
                    response = moderation_endpoint(request, operation)
                    self.assertEqual(response.status_code, status)
                    self.assertNotIn("Peer text", response.content.decode())

    def test_a_target_aware_body_becomes_a_comment_decision(self):
        report = str(uuid4())
        body = {"action": "remove", "reason_code": "harassment", "policy_version": "community_v1", "version": 2}
        self.peer.return_value = StatusResponse(200, json.dumps({"id": str(uuid4()), "video_id": str(uuid4()),
                                                           "action": "remove", "status": "applied"}).encode())
        request = RequestFactory().post("/x", json.dumps(body), content_type="application/json",
                                        HTTP_IDEMPOTENCY_KEY="decision-key-00001")
        response = moderation_endpoint(request, "report_decision", target_id=report)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.peer.call_args.args[1], "/internal/moderation/comment_decision")
        self.assertEqual(json.loads(self.peer.call_args.kwargs["payload"])["data"],
                         {**body, "target_id": report, "key": "decision-key-00001"})
        for bad in ({**body, "action": "delete"}, {**body, "version": 0}, {**body, "reason": "x" * 20},
                    {**body, "policy_version": "Bad Version"}):
            request = RequestFactory().post("/x", json.dumps(bad), content_type="application/json",
                                            HTTP_IDEMPOTENCY_KEY="decision-key-00002")
            self.assertEqual(moderation_endpoint(request, "report_decision", target_id=report).status_code, 400, bad)


class CommentContextGatewayTests(CommentModerationGatewayTests):
    """CM-R-020: the assigned reviewer's comment context, with the author's standing composed here."""

    def context(self, author):
        self.report, self.video = str(uuid4()), str(uuid4())
        comment = {"id": str(uuid4()), "video_id": self.video, "parent_id": None, "text": "rude words",
                   "state": "published", "version": 1, "created_at": "2026-12-02T00:00:00+00:00",
                   "author": {"public_account_id": str(uuid4()), "display_name": "Ama", "avatar_asset_id": None},
                   "removal_source": None, "decision_id": None, "appeal_allowed": False, "pinned": False,
                   "visible_reply_count": 0, "own": False}
        return {"report_id": self.report, "comment": comment,
                "video": {"id": self.video, "title": "Morning run", "state": "published"},
                "author_account_id": author, "retained_text": None, "retention_authorized": False,
                "evidence_reference": None}

    def get(self, moderation, identity=None, creators=None):
        from service.moderation import comment_context

        answers = [StatusResponse(200, json.dumps(moderation).encode())]
        if creators is not None:
            answers.append(StatusResponse(200, json.dumps(creators).encode()))
        self.peer.side_effect = answers
        with patch("service.accounts._invoke", return_value=JsonResponse(identity or {}, status=200)) as invoke:
            response = comment_context(RequestFactory().get("/x", HTTP_AUTHORIZATION="Bearer token"), uuid4())
        return response, invoke

    def test_the_author_account_becomes_one_standing_word_and_never_leaves_the_gateway(self):
        author = str(uuid4())
        for identity, creators, expected in (("active", "active", "active"), ("active", "warned", "warned"),
                                             ("active", "restricted", "restricted"),
                                             ("active", "suspended", "suspended"), ("suspended", None, "suspended"),
                                             ("erased", None, "erased")):
            response, invoke = self.get(self.context(author), {"account_id": author, "standing": identity},
                                        {"standing": creators} if creators else None)
            body = json.loads(response.content)
            self.assertEqual((response.status_code, body["author_standing"]), (200, expected), (identity, creators))
            self.assertNotIn("author_account_id", body)
            self.assertNotIn(author, response.content.decode())
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(invoke.call_args.args[:2], ("/internal/auth/account-standing",
                                                         {"access_token": "token", "account_id": author}))
        self.assertEqual(self.peer.call_args_list[-3].args[1], "/internal/creators/restrictions/standing")
        response, invoke = self.get(self.context(None))
        self.assertEqual((response.status_code, json.loads(response.content)["author_standing"]), (200, "erased"))
        invoke.assert_not_called()

    def test_anything_unexpected_is_unavailable_rather_than_a_guessed_standing(self):
        author = str(uuid4())
        for identity, creators in (({"account_id": str(uuid4()), "standing": "active"}, None),
                                   ({"account_id": author, "standing": "banned"}, None),
                                   ({"account_id": author, "standing": "active"}, {"standing": "erased"}),
                                   ({"account_id": author, "standing": "active"}, {"standing": "active", "x": 1})):
            self.assertEqual(self.get(self.context(author), identity, creators)[0].status_code, 503)
        for change in ({"retained_text": "old"}, {"retention_authorized": True}, {"extra": 1},
                       {"video": {"id": str(uuid4()), "title": "x", "state": "published"}}):
            self.assertEqual(self.get({**self.context(author), **change})[0].status_code, 503, change)

    def test_the_shared_contract_vector_is_exactly_what_the_gateway_sends_the_console(self):
        """E-17: packages/contracts/vectors/comment_moderation_context_v1.json is also accepted by the console's own
        validator (apps/web_django/tests/test_comment_contract_alignment.py), so drift on either side fails a test."""
        vector = json.loads((Path(__file__).resolve().parents[3] / "packages" / "contracts" / "vectors"
                             / "comment_moderation_context_v1.json").read_text())
        expected, author = vector["response"], vector["author_account_id"]
        moderation = {key: value for key, value in expected.items() if key != "author_standing"}
        response, _ = self.get({**moderation, "author_account_id": author},
                               {"account_id": author, "standing": expected["author_standing"]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content), expected)

    def test_the_comment_context_fields_are_exactly_doc_205(self):
        import yaml
        from service.comments import COMMENT_FIELDS
        from service.moderation import CONTEXT_FIELDS

        schemas = yaml.safe_load((Path(__file__).resolve().parents[3] / "docs" / "architecture"
                                  / "DOC-205_OpenAPI_3_1_DRAFT.yaml").read_text())["components"]["schemas"]
        self.assertEqual(set(COMMENT_FIELDS), set(schemas["P2Comment"]["properties"]))
        self.assertLessEqual(set(schemas["P2Comment"]["required"]), set(COMMENT_FIELDS))
        self.assertEqual(CONTEXT_FIELDS | {"author_standing"},
                         set(schemas["P2CommentModerationContext"]["properties"]))

    def test_only_an_mfa_reviewer_with_a_verified_email_and_no_query_reaches_moderation(self):
        from service.moderation import comment_context

        with patch("service.moderation.authenticated_actor", return_value=(self.reviewer, "viewer")):
            self.assertEqual(comment_context(RequestFactory().get("/x"), uuid4()).status_code, 403)
        for change in ({"mfa_verified": False}, {"email_verified": False}):
            with patch("service.standing.identity_context", return_value={
                    "account_id": self.reviewer, "account_status": "active", "mfa_verified": True,
                    "email_verified": True, **change}):
                self.assertEqual(comment_context(RequestFactory().get("/x"), uuid4()).status_code, 403)
        self.assertEqual(comment_context(RequestFactory().get("/x", {"a": "1"}), uuid4()).status_code, 400)
        self.assertEqual(comment_context(RequestFactory().post("/x"), uuid4()).status_code, 405)
        self.peer.assert_not_called()


class AdReportGatewayTests(SimpleTestCase):
    """FP-GA "Report this ad" (audit BE-14): POST /reports with a google_ad target goes to Moderation's ad intake."""
    KEY = "ad-report-key-0123456789"

    def body(self, **overrides):
        return {"target": {"type": "google_ad", "response_id": "sdk-1", "placement_id": "feed_banner",
                           "platform": "ios", "format": "native"}, "reason": "harmful", **overrides}

    def post(self, body, key=KEY):
        request = RequestFactory().post("/api/v1/reports", body, content_type="application/json",
                                        **({"HTTP_IDEMPOTENCY_KEY": key} if key else {}))
        return moderation_endpoint(request, "report")

    @patch("service.moderation.signed_internal_request")
    @patch("service.moderation.authenticated_actor")
    def test_the_session_account_reports_and_the_response_id_never_comes_back(self, actor, peer):
        account, report = str(uuid4()), str(uuid4())
        actor.return_value = (account, "viewer")
        receipt = {"id": report, "target": {"type": "google_ad", "id": report}, "status": "open",
                   "created_at": "2026-12-19T10:00:00+00:00"}
        response = type("R", (Response,), {"status": 202})(json.dumps(receipt).encode())
        peer.return_value = response
        with self.settings(ENVIRONMENT="local"):
            answer = self.post(self.body(details="misleading"))
        self.assertEqual((answer.status_code, json.loads(answer.content)), (202, receipt))
        self.assertIn("no-store", answer["Cache-Control"])
        self.assertEqual(peer.call_args.args[:2], ("moderation", "/internal/moderation/ad_report"))
        self.assertEqual(json.loads(peer.call_args.kwargs["payload"]),
                         {"actor_id": account, "role": "viewer",
                          "data": {**self.body(details="misleading"), "key": self.KEY}})
        # An answer that leaks anything else is refused.
        peer.return_value = type("R", (Response,), {"status": 202})(
            json.dumps({**receipt, "response_id": "sdk-1"}).encode())
        with self.settings(ENVIRONMENT="local"):
            self.assertEqual(self.post(self.body()).status_code, 503)

    @patch("service.moderation.signed_internal_request")
    @patch("service.moderation.authenticated_actor", return_value=(str(uuid4()), "viewer"))
    def test_malformed_bodies_a_missing_key_and_a_closed_staging_are_refused_before_forwarding(self, actor, peer):
        with self.settings(ENVIRONMENT="local"):
            for body in (self.body(video_id=str(uuid4())), self.body(target={"type": "comment", "id": str(uuid4())}),
                         self.body(target={"type": "google_ad"}), {"target": self.body()["target"]}):
                self.assertEqual(self.post(body).status_code, 400, body)
            self.assertEqual(self.post(self.body(), key=None).status_code, 400)
        with self.settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset({"moderation"})):
            self.assertEqual(self.post(self.body()).status_code, 400)
        peer.assert_not_called()

import json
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

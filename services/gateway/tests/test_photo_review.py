"""D-10: the moderator profile photo review routes check the reviewer, the request and every answer."""
import io
import json
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

from django.http import JsonResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from service import photo_review
from .test_accounts import Response


def refused(code, body):
    raw = json.dumps(body).encode()
    return HTTPError("https://moderation/internal", code, "refused", {}, io.BytesIO(raw))


class PhotoReviewGatewayTests(SimpleTestCase):
    def setUp(self):
        self.reviewer, self.photo = str(uuid4()), str(uuid4())
        self.identity = {"account_id": self.reviewer, "account_status": "active", "mfa_verified": True,
                         "email_verified": True}
        for target, value in (("service.photo_review.authenticated_actor", (self.reviewer, "moderator")),
                              ("service.standing.identity_context", self.identity)):
            patcher = patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch("service.photo_review.signed_internal_request")
        self.peer = patcher.start()
        self.addCleanup(patcher.stop)

    def answer(self, body, status=200):
        self.peer.return_value = Response(status, json.dumps(body).encode())

    def sent(self):
        return self.peer.call_args.args[1], json.loads(self.peer.call_args.kwargs["payload"])

    def item(self, **change):
        return {"id": self.photo, "state": "pending", "submitted_at": "2026-12-12T10:00:00+00:00", **change}

    def decide(self, body, key="k" * 16):
        headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
        request = RequestFactory().post("/x", json.dumps(body), content_type="application/json", **headers)
        return photo_review.photo_decision(request, self.photo)

    def test_queue_forwards_the_cursor_with_mfa_and_checks_each_item(self):
        self.answer({"items": [self.item()], "next_cursor": self.photo})
        response = photo_review.photo_queue(RequestFactory().get("/x", {"cursor": self.photo}))
        self.assertEqual((response.status_code, json.loads(response.content)["next_cursor"]), (200, self.photo))
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.sent(), ("/internal/moderation/photo_queue", {
            "actor_id": self.reviewer, "role": "moderator", "data": {"cursor": self.photo}, "mfa_verified": True}))
        for bad in ({"items": [self.item(account_id=str(uuid4()))], "next_cursor": None},
                    {"items": [self.item(state="approved")], "next_cursor": None},
                    {"items": [self.item(submitted_at="2026-12-12T10:00:00")], "next_cursor": None},
                    {"items": [self.item()], "next_cursor": str(uuid4())},
                    {"items": [self.item()] * 21, "next_cursor": None}, {"items": []}):
            self.answer(bad)
            self.assertEqual(photo_review.photo_queue(RequestFactory().get("/x")).status_code, 503, bad)

    def test_queue_refuses_unknown_or_repeated_parameters_without_forwarding(self):
        for query in ({"cursor": "nope"}, {"status": "open"}):
            self.assertEqual(photo_review.photo_queue(RequestFactory().get("/x", query)).status_code, 400)
        self.assertEqual(photo_review.photo_queue(RequestFactory().get(f"/x?cursor={self.photo}&cursor={self.photo}"))
                         .status_code, 400)
        self.assertEqual(photo_review.photo_queue(RequestFactory().post("/x")).status_code, 405)
        self.peer.assert_not_called()

    def test_context_carries_a_short_https_preview_only_for_this_pending_photo(self):
        good = {**self.item(), "preview_url": "https://images.example/p?sig=1", "expires_in": 120}
        self.answer(good)
        response = photo_review.photo_context(RequestFactory().get("/x"), self.photo)
        self.assertEqual((response.status_code, json.loads(response.content)), (200, good))
        self.assertEqual(self.sent()[1]["data"], {"target_id": self.photo})
        self.answer({**self.item(state="approved"), "preview_url": None, "expires_in": None})
        self.assertEqual(photo_review.photo_context(RequestFactory().get("/x"), self.photo).status_code, 200)
        for change in ({"id": str(uuid4())}, {"preview_url": "http://images.example/p"}, {"expires_in": 3600},
                       {"expires_in": None}, {"state": "approved"}, {"account_id": str(uuid4())}):
            self.answer({**good, **change})
            self.assertEqual(photo_review.photo_context(RequestFactory().get("/x"), self.photo).status_code, 503,
                             change)

    def test_decision_is_shaped_here_and_its_answer_must_match(self):
        self.answer({"id": str(uuid4()), "photo_id": self.photo, "action": "reject", "status": "applied"})
        body = {"action": "reject", "reason_code": "spam", "policy_version": "photos_v1"}
        self.assertEqual(self.decide(body).status_code, 200)
        self.assertEqual(self.sent(), ("/internal/moderation/photo_decision", {
            "actor_id": self.reviewer, "role": "moderator", "mfa_verified": True,
            "data": {**body, "target_id": self.photo, "key": "k" * 16}}))
        for answer in ({"id": str(uuid4()), "photo_id": str(uuid4()), "action": "reject", "status": "applied"},
                       {"id": str(uuid4()), "photo_id": self.photo, "action": "approve", "status": "applied"},
                       {"id": str(uuid4()), "photo_id": self.photo, "action": "reject", "status": "pending"}):
            self.answer(answer)
            self.assertEqual(self.decide(body).status_code, 503, answer)

    def test_invalid_decisions_never_reach_moderation(self):
        approve = {"action": "approve", "reason_code": None, "policy_version": "photos_v1"}
        for body in ({**approve, "reason_code": "spam"}, {**approve, "action": "reject"},
                     {**approve, "action": "reject", "reason_code": "rude"}, {**approve, "action": "remove"},
                     {**approve, "policy_version": "V1"}, {**approve, "extra": 1}, ["approve"]):
            self.assertEqual(self.decide(body).status_code, 400, body)
        self.assertEqual(self.decide(approve, key=None).status_code, 400)
        self.assertEqual(self.decide(approve, key="short").status_code, 400)
        self.assertEqual(photo_review.photo_decision(RequestFactory().get("/x"), self.photo).status_code, 405)
        self.peer.assert_not_called()

    def test_only_coded_refusals_pass_through_and_everything_else_is_unavailable(self):
        approve = {"action": "approve", "reason_code": None, "policy_version": "photos_v1"}
        for code, body, expected in ((409, {"detail": "x", "code": "photo_changed"}, 409),
                                     (409, {"detail": "x", "code": "idempotency_conflict"}, 409),
                                     (403, {"detail": "x", "code": "assignment_required"}, 403),
                                     (404, {"detail": "Photo not found"}, 404),
                                     (409, {"detail": "x", "code": "account_id=abc"}, 503),
                                     (409, {"detail": "x"}, 503), (500, {"detail": "x"}, 503),
                                     (403, {"detail": "x", "code": "photo_changed"}, 503)):
            self.peer.side_effect = refused(code, body)
            response = self.decide(approve)
            self.assertEqual(response.status_code, expected, (code, body))
            if expected in (403, 409):
                self.assertEqual(json.loads(response.content), body)
        self.peer.side_effect = OSError
        self.assertEqual(self.decide(approve).status_code, 503)

    def test_only_an_mfa_reviewer_with_a_verified_email_reaches_moderation(self):
        with patch("service.photo_review.authenticated_actor", return_value=(self.reviewer, "creator")):
            self.assertEqual(photo_review.photo_queue(RequestFactory().get("/x")).status_code, 403)
        with patch("service.photo_review.authenticated_actor",
                   return_value=JsonResponse({"detail": "Unauthorized"}, status=401)):
            self.assertEqual(photo_review.photo_queue(RequestFactory().get("/x")).status_code, 401)
        for change in ({"mfa_verified": False}, {"email_verified": False}, {"account_id": str(uuid4())}):
            with patch("service.standing.identity_context", return_value={**self.identity, **change}):
                self.assertEqual(photo_review.photo_context(RequestFactory().get("/x"), self.photo).status_code,
                                 403, change)
        self.peer.assert_not_called()


class PhotoRouteTests(SimpleTestCase):
    @override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset({"moderation"}))
    def test_staging_keeps_the_routes_closed_without_the_profile_photos_capability(self):
        from service.capabilities import enabled

        self.assertTrue(enabled("moderation"))
        self.assertFalse(enabled("profile_photos"))

    @override_settings(ENVIRONMENT="production")
    def test_production_keeps_them_closed(self):
        from service.capabilities import enabled

        self.assertFalse(enabled("profile_photos"))

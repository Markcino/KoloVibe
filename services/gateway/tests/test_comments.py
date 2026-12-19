"""FP-CM gateway routes: the actor comes from Identity and Creators only, the video must be public in Content,
mutations need an Idempotency-Key, the configuration needs a live MFA administrator, and every Engagement answer is
checked before it leaves."""
import json
import secrets
import uuid
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

from django.http import JsonResponse
from django.test import SimpleTestCase
from django.urls import reverse

from tests.test_accounts import Response

ACCOUNT = "00000000-0000-4000-8000-000000000001"
VIDEO = "00000000-0000-4000-8000-000000000002"
CREATOR = "00000000-0000-4000-8000-000000000003"
COMMENT = "00000000-0000-4000-8000-000000000004"
PUBLIC = "00000000-0000-4000-8000-000000000005"
ITEM = {"id": COMMENT, "video_id": VIDEO, "parent_id": None, "text": "Nice", "state": "published", "version": 1,
        "created_at": "2026-12-02T00:00:00+00:00", "removal_source": None, "decision_id": None,
        "appeal_allowed": False, "pinned": False, "visible_reply_count": 0, "own": False,
        "author": {"public_account_id": PUBLIC, "display_name": "Ada", "avatar_asset_id": None}}
CONFIG = {"max_length": 500, "edit_window_minutes": 15, "anonymous_read": False, "auto_hide_reports": 3,
          "rate_per_minute": 5, "rate_per_day": 200, "per_video_flood_limit": None, "retention_policy_id": None,
          "version": 1}


def validated(role="viewer", verified=True, photo=None):
    return JsonResponse({"user": {"id": ACCOUNT, "roles": [role], "display_name": "Ada"}, "email_verified": verified,
                         "profile_photo_id": photo})


class CommentGatewayTests(SimpleTestCase):
    def setUp(self):
        self.auth = {"HTTP_AUTHORIZATION": f"Bearer {secrets.token_urlsafe(24)}"}
        self.role = "viewer"
        self.mfa = True
        self.photo = None
        self.invoke = self.patch("service.comments._invoke",
                                 side_effect=lambda *a, **k: validated(self.role, photo=self.photo))
        self.standing = self.patch("service.comments._creator_standing",
                                   return_value={"creator_id": None, "creator_status": None})
        self.patch("service.comments.identity_context", side_effect=lambda request: {
            "account_id": ACCOUNT, "account_status": "active", "mfa_verified": self.mfa, "email_verified": True})
        self.video = self.patch("service.comments.read_public_video", return_value=JsonResponse(
            {"id": VIDEO, "creator_id": CREATOR}))
        self.engagement = self.patch("service.comments.signed_internal_request")

    def patch(self, target, **kwargs):
        patcher = patch(target, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def answer(self, status, body=b""):
        self.engagement.return_value = Response(status, body if isinstance(body, bytes) else json.dumps(body).encode())

    def sent(self, index=-1):
        return json.loads(self.engagement.call_args_list[index].kwargs["payload"])

    def test_credentialless_requests_never_reach_a_service(self):
        response = self.client.post(reverse("api-video-comments", args=[VIDEO]), data="not json",
                                    content_type="application/json")
        self.assertEqual(response.status_code, 401)
        self.engagement.assert_not_called()
        self.video.assert_not_called()

    def test_listing_builds_the_actor_and_video_from_services_and_checks_the_page(self):
        self.answer(200, {"items": [ITEM], "next_cursor": None, "comments_off": False})
        response = self.client.get(reverse("api-video-comments", args=[VIDEO]) + "?limit=5&sort=top", **self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.sent(), {
            "operation": "list", "data": {"limit": 5, "order": "top"}, "video": {"video_id": VIDEO, "creator_id": CREATOR},
            "actor": {"account_id": ACCOUNT, "role": "viewer", "display_name": "Ada", "avatar_id": None,
                      "email_verified": True, "mfa_verified": False, "creator_id": None, "posting_allowed": True}})
        for query in ("?limit=0", "?limit=51", "?order=old", "?order=top&sort=newest", "?x=1", "?limit=1&limit=2"):
            self.assertEqual(self.client.get(reverse("api-video-comments", args=[VIDEO]) + query,
                                             **self.auth).status_code, 400, query)

    def test_a_leaking_or_inconsistent_answer_never_leaves_the_gateway(self):
        for bad in ({**ITEM, "author_account_id": ACCOUNT}, {**ITEM, "state": "removed"},
                    {**ITEM, "appeal_allowed": True}, {**ITEM, "text": "x" * 501}, {**ITEM, "own": "yes"},
                    {k: v for k, v in ITEM.items() if k != "own"}):
            self.answer(200, {"items": [bad], "next_cursor": None, "comments_off": False})
            self.assertEqual(self.client.get(reverse("api-video-comments", args=[VIDEO]), **self.auth).status_code,
                             503, bad)
        for page in ({"items": [ITEM] * 51, "next_cursor": None, "comments_off": False},
                     {"items": [ITEM], "next_cursor": None},  # the list must say whether comments are off
                     {"items": [ITEM], "next_cursor": None, "comments_off": True},  # off never carries items
                     {"items": [], "next_cursor": None, "comments_off": "no"}):
            self.answer(200, page)
            self.assertEqual(self.client.get(reverse("api-video-comments", args=[VIDEO]), **self.auth).status_code,
                             503, page)
        self.answer(200, {"items": [], "next_cursor": None, "comments_off": True})
        response = self.client.get(reverse("api-video-comments", args=[VIDEO]), **self.auth)
        self.assertEqual((response.status_code, response.json()["comments_off"]), (200, True))

    def test_a_video_that_is_not_public_is_not_found(self):
        self.video.return_value = JsonResponse({"detail": "Not found"}, status=404)
        response = self.client.get(reverse("api-video-comments", args=[VIDEO]), **self.auth)
        self.assertEqual(response.status_code, 404)
        self.engagement.assert_not_called()

    def test_posting_needs_an_idempotency_key_and_carries_suspension(self):
        url = reverse("api-video-comments", args=[VIDEO])
        body = json.dumps({"text": "Nice"})
        self.assertEqual(self.client.post(url, data=body, content_type="application/json", **self.auth).status_code,
                         400)
        self.engagement.assert_not_called()
        self.standing.return_value = {"creator_id": CREATOR, "creator_status": "suspended"}
        self.role = "creator"
        self.answer(202, ITEM)
        response = self.client.post(url, data=body, content_type="application/json", HTTP_IDEMPOTENCY_KEY="k1",
                                    **self.auth)
        self.assertEqual(response.status_code, 202)
        sent = self.sent()
        self.assertEqual((sent["idempotency_key"], sent["data"]), ("k1", {"text": "Nice"}))
        self.assertEqual((sent["actor"]["creator_id"], sent["actor"]["posting_allowed"]), (CREATOR, False))
        # The author is never taken from the request.
        response = self.client.post(url, data=json.dumps({"text": "x", "author": ACCOUNT}),
                                    content_type="application/json", HTTP_IDEMPOTENCY_KEY="k2", **self.auth)
        self.assertEqual(response.status_code, 400)

    def test_the_approved_photo_id_from_identity_travels_with_the_comment_and_is_checked(self):
        url = reverse("api-video-comments", args=[VIDEO])
        self.photo = str(uuid.uuid4())
        self.answer(200, {"items": [], "next_cursor": None, "comments_off": False})
        self.assertEqual(self.client.get(url, **self.auth).status_code, 200)
        self.assertEqual(self.invoke.call_args.args[1]["include_profile_photo"], True)
        self.assertEqual(self.sent()["actor"]["avatar_id"], self.photo)
        calls = self.engagement.call_count
        for bad in ("not-a-uuid", 7):
            self.photo = bad
            self.assertEqual(self.client.get(url, **self.auth).status_code, 503, bad)
        self.assertEqual(self.engagement.call_count, calls)  # nothing malformed reaches Engagement

    def test_a_reply_checks_the_parent_video_is_still_public(self):
        self.engagement.side_effect = [
            Response(200, json.dumps({"comment_id": COMMENT, "video_id": VIDEO, "parent_id": None}).encode()),
            Response(202, json.dumps({**ITEM, "parent_id": COMMENT, "id": PUBLIC}).encode())]
        response = self.client.post(reverse("api-comment-replies", args=[COMMENT]), data=json.dumps({"text": "Hi"}),
                                    content_type="application/json", HTTP_IDEMPOTENCY_KEY="k", **self.auth)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(self.sent(0)["operation"], "context")
        self.assertEqual(self.sent(1)["video"], {"video_id": VIDEO, "creator_id": CREATOR})
        self.video.assert_called_once_with(VIDEO)

    def test_refusal_codes_pass_through_only_when_allowlisted(self):
        self.engagement.side_effect = HTTPError("https://engagement.invalid", 429, "", {"Retry-After": "30"}, BytesIO(
            b'{"detail":"x","code":"rate_limited"}'))
        response = self.client.post(reverse("api-video-comments", args=[VIDEO]), data=json.dumps({"text": "a"}),
                                    content_type="application/json", HTTP_IDEMPOTENCY_KEY="k", **self.auth)
        self.assertEqual((response.status_code, response.json()["code"], response["Retry-After"]),
                         (429, "rate_limited", "30"))
        self.engagement.side_effect = HTTPError("https://engagement.invalid", 409, "", {}, BytesIO(
            b'{"detail":"x","code":"internal_secret"}'))
        response = self.client.delete(reverse("api-comment", args=[COMMENT]), HTTP_IDEMPOTENCY_KEY="k", **self.auth)
        self.assertEqual((response.status_code, response.json()["code"]), (503, "unavailable"))

    def test_edit_delete_and_creator_controls(self):
        self.answer(200, {**ITEM, "version": 2})
        response = self.client.patch(reverse("api-comment", args=[COMMENT]), data=json.dumps(
            {"text": "Edited", "version": 1}), content_type="application/json", HTTP_IDEMPOTENCY_KEY="k", **self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("video", self.sent())
        self.answer(204)
        self.assertEqual(self.client.delete(reverse("api-creator-comment-remove", args=[VIDEO, COMMENT]),
                                            HTTP_IDEMPOTENCY_KEY="k", **self.auth).status_code, 204)
        self.answer(200, {"enabled": False, "pinned_comment_id": None, "word_list": ["spam"], "version": 2})
        response = self.client.put(reverse("api-video-comment-settings", args=[VIDEO]), data=json.dumps(
            {"enabled": False, "word_list": ["spam"]}), content_type="application/json", HTTP_IDEMPOTENCY_KEY="k",
            **self.auth)
        self.assertEqual(response.status_code, 200)
        # The contract requires the word list on the creator default (P2CommentDefaults).
        response = self.client.put(reverse("api-comment-defaults"), data=json.dumps(
            {"default_mode": "open", "version": 1}), content_type="application/json", HTTP_IDEMPOTENCY_KEY="k",
            **self.auth)
        self.assertEqual(response.status_code, 400)

    def test_the_owner_reads_settings_and_defaults_and_each_answer_is_checked(self):
        settings = {"enabled": True, "pinned_comment_id": None, "word_list": ["spam"], "version": 3}
        self.answer(200, settings)
        url = reverse("api-video-comment-settings", args=[VIDEO])
        response = self.client.get(url, **self.auth)
        self.assertEqual((response.status_code, response.json()), (200, settings))
        self.assertEqual(self.sent()["operation"], "settings_read")
        self.assertEqual(self.sent()["video"], {"video_id": VIDEO, "creator_id": CREATOR})
        self.assertNotIn("idempotency_key", self.sent())
        self.assertEqual(self.client.get(url + "?x=1", **self.auth).status_code, 400)
        for bad in ({**settings, "version": 0}, {**settings, "word_list": [""]}, {**settings, "extra": 1},
                    {k: v for k, v in settings.items() if k != "version"}):
            self.answer(200, bad)
            self.assertEqual(self.client.get(url, **self.auth).status_code, 503, bad)
        defaults = {"default_mode": "open", "word_list": [], "version": 1}
        self.answer(200, defaults)
        response = self.client.get(reverse("api-comment-defaults"), **self.auth)
        self.assertEqual((response.status_code, self.sent()["operation"]), (200, "defaults_read"))
        self.assertNotIn("video", self.sent())
        self.engagement.side_effect = HTTPError("https://engagement.invalid", 403, "", {}, BytesIO(
            b'{"detail":"x","code":"creator_required"}'))
        response = self.client.get(reverse("api-comment-defaults"), **self.auth)
        self.assertEqual((response.status_code, response.json()["code"]), (403, "creator_required"))
        self.engagement.reset_mock(side_effect=True)
        self.assertEqual(self.client.get(url).status_code, 401)  # no session, nothing forwarded
        self.engagement.assert_not_called()

    def test_block_list_is_paged_and_checked(self):
        block = {"account_id": PUBLIC, "display_name": "Ada", "created_at": "2026-12-02T00:00:00+00:00"}
        self.answer(200, {"items": [block], "next_cursor": "c"})
        response = self.client.get(reverse("api-blocks") + "?limit=100", **self.auth)
        self.assertEqual((response.status_code, self.sent()["data"]), (200, {"limit": 100}))
        self.assertEqual(self.client.get(reverse("api-blocks") + "?limit=101", **self.auth).status_code, 400)
        self.answer(200, {"items": [{**block, "blocker_account_id": ACCOUNT}], "next_cursor": None})
        self.assertEqual(self.client.get(reverse("api-blocks"), **self.auth).status_code, 503)
        self.answer(202, block)
        self.assertEqual(self.client.post(reverse("api-blocks"), data=json.dumps({"account_id": PUBLIC}),
                                          content_type="application/json", HTTP_IDEMPOTENCY_KEY="k",
                                          **self.auth).status_code, 202)

    def test_configuration_needs_a_live_mfa_administrator_before_anything_is_forwarded(self):
        url = reverse("api-comment-configuration")
        for role, mfa in (("viewer", True), ("moderator", True), ("administrator", False)):
            self.role, self.mfa = role, mfa
            self.assertEqual(self.client.get(url, **self.auth).status_code, 403, role)
            self.assertEqual(self.client.put(url, data="{}", content_type="application/json",
                                             HTTP_IDEMPOTENCY_KEY="k", **self.auth).status_code, 403, role)
        self.engagement.assert_not_called()
        self.role, self.mfa = "administrator", True
        self.answer(200, CONFIG)
        response = self.client.get(url, **self.auth)
        self.assertEqual((response.status_code, self.sent()["actor"]["mfa_verified"]), (200, True))
        body = {**CONFIG, "per_video_flood_limit": 20, "retention_policy_id": PUBLIC, "reason_code": "owner_set"}
        self.answer(200, {**CONFIG, "per_video_flood_limit": 20, "retention_policy_id": PUBLIC, "version": 2})
        response = self.client.put(url, data=json.dumps(body), content_type="application/json",
                                   HTTP_IDEMPOTENCY_KEY="k", **self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.sent()["data"], body)

    def test_a_report_checks_visibility_and_the_public_video_then_goes_to_moderation(self):
        url = reverse("api-comment-report", args=[COMMENT])
        receipt = {"id": PUBLIC, "target": {"type": "comment", "id": COMMENT}, "status": "open",
                   "created_at": "2026-12-02T00:00:00+00:00"}
        self.engagement.side_effect = [
            Response(200, json.dumps({"comment_id": COMMENT, "video_id": VIDEO, "parent_id": None}).encode()),
            Response(202, json.dumps(receipt).encode())]
        response = self.client.post(url, data=json.dumps({"reason": "spam"}), content_type="application/json",
                                    HTTP_IDEMPOTENCY_KEY="report-key-000001", **self.auth)
        self.assertEqual((response.status_code, response.json()), (202, receipt))
        call = self.engagement.call_args_list[1]
        self.assertEqual((call.args[0], call.args[1]), ("moderation", "/internal/moderation/comment_report"))
        self.assertEqual(self.sent(1), {"actor_id": ACCOUNT, "role": "viewer", "email_verified": True, "data": {
            "comment_id": COMMENT, "reason": "spam", "details": "", "key": "report-key-000001"}})
        for body, key in (({"reason": "spam"}, "short"), ({"reason": "rude"}, "report-key-000002"),
                          ({"reason": "spam", "target_id": ACCOUNT}, "report-key-000003")):
            self.assertEqual(self.client.post(url, data=json.dumps(body), content_type="application/json",
                                              HTTP_IDEMPOTENCY_KEY=key, **self.auth).status_code, 400, body)
        self.engagement.side_effect = [
            Response(200, json.dumps({"comment_id": COMMENT, "video_id": VIDEO, "parent_id": None}).encode()),
            HTTPError("https://moderation.invalid", 409, "", {}, BytesIO(b'{"detail":"x","code":"already_reported"}'))]
        response = self.client.post(url, data=json.dumps({"reason": "spam"}), content_type="application/json",
                                    HTTP_IDEMPOTENCY_KEY="report-key-000004", **self.auth)
        self.assertEqual((response.status_code, response.json()["code"]), (409, "already_reported"))
        self.engagement.side_effect = None
        self.video.return_value = JsonResponse({"detail": "Not found"}, status=404)
        self.answer(200, {"comment_id": COMMENT, "video_id": VIDEO, "parent_id": None})
        response = self.client.post(url, data=json.dumps({"reason": "spam"}), content_type="application/json",
                                    HTTP_IDEMPOTENCY_KEY="report-key-000005", **self.auth)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.engagement.call_count, 5)  # the context read only; nothing reached Moderation

    def test_an_appeal_goes_to_moderation_with_the_live_author(self):
        url = reverse("api-comment-appeal", args=[COMMENT])
        decision = "00000000-0000-4000-8000-000000000006"
        receipt = {"id": PUBLIC, "target": {"type": "comment", "id": COMMENT}, "decision_id": decision,
                   "status": "open", "created_at": "2026-12-02T00:00:00+00:00"}
        self.answer(201, receipt)
        body = {"decision_id": decision, "reason": "It was a quotation, not abuse."}
        response = self.client.post(url, data=json.dumps(body), content_type="application/json", **self.auth)
        self.assertEqual((response.status_code, response.json()), (201, receipt))
        self.assertEqual(self.engagement.call_args.args[1], "/internal/moderation/comment_appeal")
        self.assertEqual(self.sent()["data"], {"comment_id": COMMENT, **body})
        for bad in ({**body, "reason": "short"}, {"reason": body["reason"]}, {**body, "decision_id": "nope"}):
            self.assertEqual(self.client.post(url, data=json.dumps(bad), content_type="application/json",
                                              **self.auth).status_code, 400, bad)
        self.role = "moderator"
        self.assertEqual(self.client.post(url, data=json.dumps(body), content_type="application/json",
                                          **self.auth).status_code, 403)

"""FP-CM comment moderation in the console (CM-R-012 to CM-R-014, CM-R-020): the comment report and appeal queues,
one report's comment context with its decision form, and appeal decisions. The gateway is replaced by a recorder."""

import json
import re
import secrets
import uuid
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

REPORT, COMMENT, VIDEO, APPEAL, DECISION = (str(uuid.uuid4()) for _ in range(5))


def queue_item(number=0, status="open"):
    return {"id": str(uuid.UUID(int=number + 1)), "target": {"type": "comment", "id": COMMENT}, "status": status,
            "created_at": "2026-12-02T10:00:00+00:00", "video_id": VIDEO, "reason": "harassment",
            "details": "Called me names"}


def appeal_item(status="open"):
    return {"id": APPEAL, "target": {"type": "comment", "id": COMMENT}, "decision_id": DECISION, "status": status,
            "created_at": "2026-12-02T10:00:00+00:00", "video_id": VIDEO, "reason": "It was a joke between friends"}


def context(text="<script>alert(1)</script> rude words", state="published"):
    return {"report_id": REPORT, "author_standing": "warned", "retained_text": None, "retention_authorized": False,
            "evidence_reference": None, "video": {"id": VIDEO, "title": "Morning run", "state": "published"},
            "comment": {"id": COMMENT, "video_id": VIDEO, "parent_id": None, "text": text, "state": state,
                        "version": 3, "created_at": "2026-12-02T10:00:00+00:00",
                        "author": {"public_account_id": str(uuid.uuid4()), "display_name": "Ama",
                                   "avatar_asset_id": None},
                        "removal_source": None, "decision_id": None, "appeal_allowed": False, "pinned": False,
                        "visible_reply_count": 0, "own": False}}


@override_settings(COMMENT_POLICY_VERSION="cm_2026_12")
class CommentModerationConsoleTests(TestCase):
    def setUp(self):
        self.account = {"id": str(uuid.uuid4()), "email": "mod@example.test", "display_name": "Reviewer",
                        "roles": ["moderator"]}
        self.access = secrets.token_urlsafe(36)
        self.refresh = str(uuid.uuid4()) + "." + secrets.token_urlsafe(48)
        self.sign_in()

    def sign_in(self):
        with patch("web.views._api", return_value=(202, {"mfa_required": True,
                                                         "challenge_token": secrets.token_urlsafe(48), "expires_in": 300})):
            self.client.post(reverse("login"), {"email": self.account["email"], "password": secrets.token_urlsafe(30)})
        with patch("web.views._api", return_value=(200, {"user": self.account, "access_token": self.access,
                                                         "refresh_token": self.refresh})):
            self.assertEqual(self.client.post(reverse("login-mfa"), {"code": "012345"}).status_code, 302)

    def call(self, method, path, answer, data=None):
        """`answer(path, kwargs)` is the gateway's (status, body) for each business request; /me is the account."""
        calls = []

        def fake(request_path, **kwargs):
            if request_path == "/me":
                return 200, self.account
            calls.append((request_path, kwargs))
            return answer(request_path, kwargs)
        with patch("web.views._api", side_effect=fake):
            response = getattr(self.client, method)(path, data or {})
        return response, calls

    def intent(self, response):
        return re.search(r'name="intent" value="([^"]+)"', response.content.decode()).group(1)

    # --- queues --------------------------------------------------------------------------------

    def test_the_report_queue_asks_only_for_comment_targets_and_links_each_report(self):
        items = [queue_item(n) for n in range(2)]
        response, calls = self.call("get", reverse("comment-reports"),
                                    lambda path, kw: (200, {"items": items, "next_cursor": items[-1]["id"]}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls[0][0], "/moderation/reports?target_type=comment")
        self.assertContains(response, reverse("comment-report", args=[items[0]["id"]]))
        self.assertContains(response, "Harassment")
        self.assertContains(response, f'rel="next" href="?cursor={items[-1]["id"]}&amp;status=open"')
        response, calls = self.call("get", reverse("comment-reports") + "?status=dismissed",
                                    lambda path, kw: (200, {"items": [], "next_cursor": None}))
        self.assertEqual(calls[0][0], "/moderation/reports?target_type=comment&status=dismissed")
        self.assertContains(response, "No comment reports match this status.")

    def test_invalid_queries_never_reach_the_gateway(self):
        for bad in ("?status=hidden", "?cursor=nope", "?x=1", "?status=open&status=open"):
            with self.subTest(bad=bad):
                response, calls = self.call("get", reverse("comment-reports") + bad, lambda p, k: (200, {}))
                self.assertEqual((response.status_code, calls), (400, []))

    def test_a_leaking_or_inconsistent_queue_is_never_shown(self):
        for bad in ({"items": [{**queue_item(), "reporter_id": str(uuid.uuid4())}], "next_cursor": None},
                    {"items": [{**queue_item(), "target": {"type": "video", "id": VIDEO}}], "next_cursor": None},
                    {"items": [queue_item()], "next_cursor": str(uuid.uuid4())},
                    {"items": [queue_item(status="hidden")], "next_cursor": None}):
            with self.subTest(bad=bad):
                response, _ = self.call("get", reverse("comment-reports"), lambda p, k, b=bad: (200, b))
                self.assertEqual(response.status_code, 503)
                self.assertNotContains(response, "Called me names", status_code=503)

    def test_a_refused_queue_shows_the_fixed_refusal_never_the_gateway_text(self):
        response, _ = self.call("get", reverse("comment-reports"),
                                lambda p, k: (400, {"detail": "Unsupported target type"}))
        self.assertEqual(response.status_code, 400)
        self.assertNotContains(response, "Unsupported target type", status_code=400)

    # --- one report ----------------------------------------------------------------------------

    def test_the_context_shows_the_comment_as_text_and_the_standing_word_only(self):
        response, calls = self.call("get", reverse("comment-report", args=[REPORT]), lambda p, k: (200, context()))
        self.assertEqual(calls[0][0], f"/moderation/reports/{REPORT}/comment-context")
        text = response.content.decode()
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; rude words", text)  # autoescaped, never markup
        self.assertNotIn("<script>alert(1)", text)
        self.assertIn("Author standing: Warned", text)
        self.assertIn("cm_2026_12", text)

    def test_the_report_page_shows_the_gateways_contract_vector_response(self):
        """E-17: the Gateway's exact response (shared vector, also checked in the Gateway's tests) is shown."""
        body = json.loads((Path(__file__).resolve().parents[3] / "packages" / "contracts" / "vectors"
                           / "comment_moderation_context_v1.json").read_text())["response"]
        response, calls = self.call("get", reverse("comment-report", args=[body["report_id"]]),
                                    lambda path, kwargs: (200, body))
        self.assertEqual(calls[0][0], f"/moderation/reports/{body['report_id']}/comment-context")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, body["comment"]["text"])
        self.assertContains(response, "Author standing: Suspended")

    def test_a_context_that_leaks_or_reveals_retained_text_is_never_shown(self):
        for bad in ({**context(), "author_account_id": str(uuid.uuid4())},
                    {**context(), "retained_text": "old words", "retention_authorized": True},
                    {**context(), "author_standing": "unknown"},
                    {**context(), "report_id": str(uuid.uuid4())},
                    {**context(), "comment": {**context()["comment"], "own": "false"}},
                    {**context(), "comment": {key: value for key, value in context()["comment"].items()
                                              if key != "own"}},
                    context(state="removed")):  # text on a removed comment
            with self.subTest(bad=bad):
                response, _ = self.call("get", reverse("comment-report", args=[REPORT]),
                                        lambda p, k, b=bad: (200, b))
                self.assertEqual(response.status_code, 503)

    def test_a_decision_sends_the_reason_code_policy_and_comment_version_with_a_key(self):
        page, _ = self.call("get", reverse("comment-report", args=[REPORT]), lambda p, k: (200, context()))
        intent = self.intent(page)
        applied = {"id": str(uuid.uuid4()), "video_id": VIDEO, "action": "hide", "status": "applied"}
        response, calls = self.call("post", reverse("comment-report", args=[REPORT]), lambda p, k: (201, applied),
                                    {"intent": intent, "action": "hide", "reason_code": "harassment"})
        self.assertContains(response, "recorded and audited")
        path, kwargs = calls[0]
        self.assertEqual((path, kwargs["method"]), (f"/moderation/reports/{REPORT}/decisions", "POST"))
        self.assertEqual(kwargs["data"], {"action": "hide", "reason_code": "harassment",
                                          "policy_version": "cm_2026_12", "version": 3})
        self.assertRegex(kwargs["idempotency_key"], r"^[A-Za-z0-9_-]{16,128}$")

    def test_removal_needs_a_second_explicit_step(self):
        page, _ = self.call("get", reverse("comment-report", args=[REPORT]), lambda p, k: (200, context()))
        intent = self.intent(page)
        form = {"intent": intent, "action": "remove", "reason_code": "harassment"}
        response, calls = self.call("post", reverse("comment-report", args=[REPORT]), lambda p, k: (500, {}), form)
        self.assertContains(response, "Confirm your decision")
        self.assertEqual(calls, [])
        applied = {"id": str(uuid.uuid4()), "video_id": VIDEO, "action": "remove", "status": "applied"}
        response, calls = self.call("post", reverse("comment-report", args=[REPORT]), lambda p, k: (201, applied),
                                    {**form, "confirmed": "1"})
        self.assertEqual(len(calls), 1)
        self.assertContains(response, "recorded and audited")

    def test_a_forged_or_reused_intent_and_unknown_values_are_refused_before_the_gateway(self):
        page, _ = self.call("get", reverse("comment-report", args=[REPORT]), lambda p, k: (200, context()))
        intent = self.intent(page)
        other = str(uuid.uuid4())
        for target, form in ((REPORT, {"intent": "forged", "action": "hide", "reason_code": "spam"}),
                             (other, {"intent": intent, "action": "hide", "reason_code": "spam"}),
                             (REPORT, {"intent": intent, "action": "delete", "reason_code": "spam"}),
                             (REPORT, {"intent": intent, "action": "hide", "reason_code": "rude"})):
            with self.subTest(form=form):
                response, calls = self.call("post", reverse("comment-report", args=[target]),
                                            lambda p, k: (201, {}), form)
                self.assertEqual((response.status_code, calls), (400, []))

    def test_a_decision_answer_for_another_video_or_action_is_not_reported_as_done(self):
        page, _ = self.call("get", reverse("comment-report", args=[REPORT]), lambda p, k: (200, context()))
        wrong = {"id": str(uuid.uuid4()), "video_id": str(uuid.uuid4()), "action": "hide", "status": "applied"}
        response, _ = self.call("post", reverse("comment-report", args=[REPORT]), lambda p, k: (201, wrong),
                                {"intent": self.intent(page), "action": "hide", "reason_code": "spam"})
        self.assertEqual(response.status_code, 503)

    @override_settings(COMMENT_POLICY_VERSION="")
    def test_without_a_configured_policy_version_decisions_are_switched_off(self):
        page, _ = self.call("get", reverse("comment-report", args=[REPORT]), lambda p, k: (200, context()))
        self.assertContains(page, "Decisions are switched off")
        self.assertNotContains(page, 'name="action"')
        self.assertContains(page, "Morning run")

    def test_a_malformed_policy_version_is_called_misconfigured_not_missing(self):
        """E-16: a set but unusable version gets its own wording on the queue and the report page."""
        queue = {"items": [queue_item()], "next_cursor": None}
        for value, wording in (("LOCAL-TEST-comment-v0", "is misconfigured"), ("", "is not configured")):
            with self.subTest(value=value), override_settings(COMMENT_POLICY_VERSION=value):
                page, _ = self.call("get", reverse("comment-report", args=[REPORT]), lambda p, k: (200, context()))
                listing, _ = self.call("get", reverse("comment-reports"), lambda p, k: (200, queue))
                for response in (page, listing):
                    self.assertContains(response, "the comment policy version " + wording)
                    self.assertNotContains(response, "is not configured" if value else "is misconfigured")
                    self.assertNotContains(response, "LOCAL-TEST-comment-v0")
                self.assertNotContains(page, 'name="action"')

    # --- appeals -------------------------------------------------------------------------------

    def test_an_open_appeal_is_decided_from_the_queue_with_a_reason(self):
        page, calls = self.call("get", reverse("comment-appeals"),
                                lambda p, k: (200, {"items": [appeal_item()], "next_cursor": None}))
        self.assertEqual(calls[0][0], "/moderation/appeals?target_type=comment")
        intent = self.intent(page)
        applied = {"id": str(uuid.uuid4()), "video_id": VIDEO, "action": "restore", "status": "applied"}
        response, calls = self.call("post", reverse("comment-appeal", args=[APPEAL]), lambda p, k: (201, applied),
                                    {"intent": intent, "action": "restore", "reason": "Not a violation after all"})
        self.assertContains(response, "recorded and audited")
        self.assertEqual(calls[0][0], f"/moderation/appeals/{APPEAL}/decisions")
        self.assertEqual(calls[0][1]["data"], {"action": "restore", "reason": "Not a violation after all"})
        response, calls = self.call("post", reverse("comment-appeal", args=[APPEAL]), lambda p, k: (201, applied),
                                    {"intent": intent, "action": "restore", "reason": "short"})
        self.assertEqual((response.status_code, calls), (400, []))

    def test_a_closed_appeal_has_no_decision_form(self):
        page, _ = self.call("get", reverse("comment-appeals") + "?status=denied",
                            lambda p, k: (200, {"items": [appeal_item("denied")], "next_cursor": None}))
        self.assertNotContains(page, 'name="intent"')

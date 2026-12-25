"""D-10 profile photo review in the console: the queue, one photo with its preview, and decisions."""

import re
import uuid
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from . import test_comment_moderation as comments

PHOTO = str(uuid.uuid4())
ORIGIN = "https://images.kolovibe.test"


def item(number=0):
    return {"id": str(uuid.UUID(int=number + 1)), "state": "pending", "submitted_at": "2026-12-12T10:00:00+00:00"}


def photo(state="pending", url=ORIGIN + "/images/derivatives/a/b/medium.jpg?sig=1", seconds=120):
    return {"id": PHOTO, "state": state, "submitted_at": "2026-12-12T10:00:00+00:00", "preview_url": url,
            "expires_in": seconds}


@override_settings(PHOTO_POLICY_VERSION="photos_2026_12", IMAGE_PREVIEW_ORIGIN=ORIGIN)
class PhotoReviewConsoleTests(TestCase):
    setUp = comments.CommentModerationConsoleTests.setUp
    sign_in = comments.CommentModerationConsoleTests.sign_in
    call = comments.CommentModerationConsoleTests.call

    def intent(self, response):
        return re.search(r'name="intent" value="([^"]+)"', response.content.decode()).group(1)

    def page(self, body):
        return self.call("get", reverse("photo-review", args=[PHOTO]), lambda p, k: (200, body))

    def decide(self, intent, action, reason_code="", answer=None):
        result = {"id": str(uuid.uuid4()), "photo_id": PHOTO, "action": action, "status": "applied"}
        return self.call("post", reverse("photo-review", args=[PHOTO]),
                         answer or (lambda p, k: (200, result)),
                         {"intent": intent, "action": action, "reason_code": reason_code})

    def test_the_queue_lists_pending_photos_and_pages_by_cursor(self):
        items = [item(n) for n in range(2)]
        response, calls = self.call("get", reverse("photo-queue"),
                                    lambda p, k: (200, {"items": items, "next_cursor": items[-1]["id"]}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls[0][0], "/moderation/photos")
        self.assertContains(response, reverse("photo-review", args=[items[0]["id"]]))
        self.assertContains(response, f'rel="next" href="?cursor={items[-1]["id"]}"')
        response, calls = self.call("get", reverse("photo-queue") + f"?cursor={items[-1]['id']}",
                                    lambda p, k: (200, {"items": [], "next_cursor": None}))
        self.assertEqual(calls[0][0], f"/moderation/photos?cursor={items[-1]['id']}")
        self.assertContains(response, "No profile photos are waiting for review.")

    def test_invalid_queries_and_leaking_queues_are_refused(self):
        for bad in ("?cursor=nope", "?status=open", f"?cursor={PHOTO}&cursor={PHOTO}"):
            response, calls = self.call("get", reverse("photo-queue") + bad, lambda p, k: (200, {}))
            self.assertEqual((response.status_code, calls), (400, []), bad)
        for page in ({"items": [{**item(), "account_id": str(uuid.uuid4())}], "next_cursor": None},
                     {"items": [{**item(), "state": "approved"}], "next_cursor": None},
                     {"items": [item()], "next_cursor": str(uuid.uuid4())}, {"items": [item()]}):
            response, _ = self.call("get", reverse("photo-queue"), lambda p, k, b=page: (200, b))
            self.assertEqual(response.status_code, 503, page)

    def test_closed_photo_queue_is_not_treated_as_a_missing_assignment(self):
        for code, message in (("feature_unavailable", "This feature isn&#x27;t available yet."),
                              ("assignment_required", "Access denied")):
            response, _ = self.call("get", reverse("photo-queue"), lambda p, k: (403, {"code": code}))
            self.assertContains(response, message, status_code=403)

    def test_the_preview_loads_only_from_the_approved_origin_and_only_on_this_page(self):
        response, calls = self.page(photo())
        self.assertEqual((response.status_code, calls[0][0]), (200, f"/moderation/photos/{PHOTO}"))
        self.assertContains(response, 'referrerpolicy="no-referrer"')
        self.assertContains(response, ORIGIN + "/images/derivatives/a/b/medium.jpg?sig=1")
        self.assertIn(f"img-src 'self' {ORIGIN};", response["Content-Security-Policy"])
        self.assertIn("no-store", response["Cache-Control"])
        queue, _ = self.call("get", reverse("photo-queue"), lambda p, k: (200, {"items": [], "next_cursor": None}))
        self.assertIn("img-src 'self';", queue["Content-Security-Policy"])
        for url in ("https://evil.test/x.jpg", ORIGIN + ".evil.test/x.jpg"):
            response, _ = self.page(photo(url=url))
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, url)
            self.assertContains(response, "The preview is withheld")
            self.assertIn("img-src 'self';", response["Content-Security-Policy"])

    def test_an_unset_or_unsafe_preview_origin_withholds_every_preview(self):
        for origin in ("", "http://images.kolovibe.test", ORIGIN + "/path", "https://user@images.kolovibe.test",
                       "https://images.kolovibe.test; script-src *"):
            with self.subTest(origin=origin), override_settings(IMAGE_PREVIEW_ORIGIN=origin):
                response, _ = self.page(photo())
                self.assertContains(response, "The preview is withheld")
                self.assertIn("img-src 'self';", response["Content-Security-Policy"])

    def test_a_leaking_or_inconsistent_photo_is_never_shown(self):
        for body in ({**photo(), "account_id": str(uuid.uuid4())}, {**photo(), "id": str(uuid.uuid4())},
                     photo(url="http://images.kolovibe.test/x"), photo(seconds=3600), photo(seconds=None),
                     photo(state="approved"), {**photo(), "state": "banned"}):
            response, _ = self.page(body)
            self.assertEqual(response.status_code, 503, body)

    def test_a_decided_photo_has_no_decision_form(self):
        response, _ = self.page(photo(state="approved", url=None, seconds=None))
        self.assertContains(response, "This photo is no longer waiting for review.")
        self.assertNotContains(response, 'name="intent"')

    def test_approve_and_reject_send_the_signed_key_policy_and_reason(self):
        response, _ = self.page(photo())
        intent = self.intent(response)
        response, calls = self.decide(intent, "reject", "harassment")
        self.assertContains(response, "Reject the photo: recorded and audited.")
        path, kwargs = calls[0]
        self.assertEqual(path, f"/moderation/photos/{PHOTO}/decisions")
        self.assertEqual(kwargs["method"], "POST")
        self.assertEqual(kwargs["data"], {"action": "reject", "reason_code": "harassment",
                                          "policy_version": "photos_2026_12"})
        self.assertRegex(kwargs["idempotency_key"], r"^[A-Za-z0-9_-]{16,128}$")
        response, calls = self.decide(intent, "approve")
        self.assertEqual(calls[0][1]["data"]["reason_code"], None)
        self.assertEqual(calls[0][1]["idempotency_key"], kwargs["idempotency_key"])

    def test_invalid_decisions_never_reach_the_gateway(self):
        response, _ = self.page(photo())
        intent = self.intent(response)
        for action, reason, form_intent in (("approve", "spam", intent), ("reject", "", intent),
                                            ("reject", "rude", intent), ("remove", "", intent),
                                            ("approve", "", "forged"), ("approve", "", intent + "x")):
            response, calls = self.decide(form_intent, action, reason)
            self.assertEqual((response.status_code, calls), (400, []), (action, reason))
        other = self.call("post", reverse("photo-review", args=[str(uuid.uuid4())]), lambda p, k: (200, {}),
                          {"intent": intent, "action": "approve", "reason_code": ""})
        self.assertEqual((other[0].status_code, other[1]), (400, []))
        with override_settings(PHOTO_POLICY_VERSION=""):
            response, calls = self.decide(intent, "approve")
            self.assertEqual((response.status_code, calls), (400, []))
            page, _ = self.page(photo())
            self.assertContains(page, "Decisions are switched off")

    def test_a_malformed_policy_version_is_called_misconfigured_not_missing(self):
        """E-16: a set but unusable version gets its own wording on the queue and the review page."""
        response, _ = self.page(photo())
        intent = self.intent(response)
        for value, wording in (("Photo-Review-v1", "is misconfigured"), ("", "is not configured")):
            with self.subTest(value=value), override_settings(PHOTO_POLICY_VERSION=value):
                self.assertEqual(self.decide(intent, "approve")[0].status_code, 400)
                page, _ = self.page(photo())
                listing, _ = self.call("get", reverse("photo-queue"),
                                       lambda p, k: (200, {"items": [], "next_cursor": None}))
                for shown in (page, listing):
                    self.assertContains(shown, "the profile photo policy version " + wording)
                    self.assertNotContains(shown, "is not configured" if value else "is misconfigured")

    def test_refusals_and_mismatched_answers_show_fixed_pages(self):
        response, _ = self.page(photo())
        intent = self.intent(response)
        response, _ = self.decide(intent, "approve", answer=lambda p, k: (409, {"detail": "photo_changed secret"}))
        self.assertEqual(response.status_code, 409)
        self.assertNotContains(response, "secret", status_code=409)
        response, _ = self.decide(intent, "approve", answer=lambda p, k: (200, {
            "id": str(uuid.uuid4()), "photo_id": str(uuid.uuid4()), "action": "approve", "status": "applied"}))
        self.assertEqual(response.status_code, 503)


class PhotoReviewAccessTests(TestCase):
    def test_signed_out_visitors_are_sent_to_sign_in_without_a_gateway_call(self):
        with patch("web.views._api") as api:
            for name, args in (("photo-queue", []), ("photo-review", [PHOTO])):
                response = self.client.get(reverse(name, args=args))
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response["Location"], reverse("login"))
        api.assert_not_called()

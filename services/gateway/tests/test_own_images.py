"""P2-E17 / D-10: the person's own image uploads and profile photo, checked at the Gateway."""
import io
import json
from unittest.mock import patch
from urllib.error import HTTPError
from uuid import uuid4

from django.http import JsonResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from service import own_images
from .test_accounts import Response

SHA = "a" * 64


def refused(code, body):
    return HTTPError("https://peer/internal", code, "refused", {}, io.BytesIO(json.dumps(body).encode()))


class OwnImagesGatewayTests(SimpleTestCase):
    def setUp(self):
        self.account, self.asset = str(uuid4()), str(uuid4())
        for target, value in (("service.own_images.authenticated_actor", (self.account, "viewer")),):
            patcher = patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch("service.own_images.signed_internal_request")
        self.peer = patcher.start()
        self.addCleanup(patcher.stop)

    def answer(self, status, body=None):
        self.peer.return_value = Response(status, b"" if body is None else json.dumps(body).encode())

    def sent(self):
        return self.peer.call_args.args[:2], json.loads(self.peer.call_args.kwargs["payload"])

    def request(self, method, body=None, key="k" * 16, token="token"):
        headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
        if key:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        factory = getattr(RequestFactory(), method)
        if body is None:
            return factory("/x", **headers) if method == "get" else factory("/x", "", content_type="application/json",
                                                                             **headers)
        return factory("/x", json.dumps(body), content_type="application/json", **headers)

    def intent(self, **change):
        return {"purpose": "avatar_profile", "subject_id": self.account, "content_type": "image/jpeg",
                "size_bytes": 2048, "sha256": SHA, **change}

    def handoff(self, **change):
        return {"asset_id": self.asset, "upload_url": "https://r2.example/q?sig=1",
                "expires_at": "2026-12-12T12:00:00+00:00",
                "upload_headers": {"Content-Type": "image/jpeg", "Content-Length": "2048", "If-None-Match": "*"},
                **change}

    def asset_view(self, state="ready", **change):
        body = {"id": self.asset, "state": state, "purpose": "avatar_profile", "subject_id": self.account}
        if state == "ready":
            body["derivative_id"] = str(uuid4())
        if state == "rejected":
            body["reason_code"] = "unsupported_format"
        return {**body, **change}

    def test_an_intent_forwards_the_token_and_key_and_checks_the_signed_headers(self):
        self.answer(202, self.handoff())
        response = own_images.image_assets(self.request("post", self.intent()))
        self.assertEqual(response.status_code, 202)
        self.assertIn("no-store", response["Cache-Control"])
        (service, path), payload = self.sent()
        self.assertEqual((service, path), ("content", "/internal/images/intent"))
        self.assertEqual(payload, {**self.intent(), "access_token": "token", "idempotency_key": "k" * 16})
        for change in ({"upload_url": "http://r2.example/q"}, {"upload_headers": {"Content-Type": "image/png",
                       "Content-Length": "2048", "If-None-Match": "*"}}, {"expires_at": "2026-12-12T12:00:00"},
                       {"extra": 1}):
            self.answer(202, self.handoff(**change))
            self.assertEqual(own_images.image_assets(self.request("post", self.intent())).status_code, 503, change)

    def test_invalid_intents_never_reach_content(self):
        for body in (self.intent(purpose="video"), self.intent(content_type="image/gif"), self.intent(size_bytes=0),
                     self.intent(size_bytes="1"), self.intent(sha256="A" * 64), self.intent(subject_id="me"),
                     {**self.intent(), "account_id": self.account}):
            self.assertEqual(own_images.image_assets(self.request("post", body)).status_code, 400, body)
        self.assertEqual(own_images.image_assets(self.request("post", self.intent(), key="short")).status_code, 400)
        self.assertEqual(own_images.image_assets(self.request("get")).status_code, 405)
        self.peer.assert_not_called()

    def test_status_and_completion_answer_the_asset_view_for_this_asset_only(self):
        for state in ("ready", "processing", "rejected", "quarantined"):
            self.answer(200, self.asset_view(state))
            self.assertEqual(own_images.image_asset(self.request("get", key=None), self.asset).status_code, 200)
        self.assertEqual(self.sent()[0], ("content", "/internal/images/detail"))
        self.answer(202, self.asset_view("processing"))
        self.assertEqual(own_images.image_asset_complete(self.request("post", key=None), self.asset).status_code, 202)
        self.assertEqual(self.sent(), (("content", "/internal/images/complete"),
                                       {"access_token": "token", "asset_id": self.asset}))
        for bad in (self.asset_view(id=str(uuid4())), self.asset_view("processing", derivative_id=str(uuid4())),
                    {k: v for k, v in self.asset_view("ready").items() if k != "derivative_id"},
                    self.asset_view(author_id=self.account), self.asset_view(state="ready", purpose="video")):
            self.answer(200, bad)
            self.assertEqual(own_images.image_asset(self.request("get", key=None), self.asset).status_code, 503, bad)

    def test_delete_needs_a_key_and_carries_no_body(self):
        self.answer(204)
        response = own_images.image_asset(self.request("delete"), self.asset)
        self.assertEqual((response.status_code, response.content), (204, b""))
        self.assertEqual(self.sent()[1], {"access_token": "token", "asset_id": self.asset, "idempotency_key": "k" * 16})
        self.answer(204, {"leak": 1})
        self.assertEqual(own_images.image_asset(self.request("delete"), self.asset).status_code, 503)
        self.peer.reset_mock()
        self.assertEqual(own_images.image_asset(self.request("delete", key=None), self.asset).status_code, 400)
        self.peer.assert_not_called()

    def test_profile_photo_read_submit_and_remove(self):
        view = {"id": str(uuid4()), "state": "pending", "derivative_id": str(uuid4()),
                "submitted_at": "2026-12-12T10:00:00+00:00"}
        self.answer(200, {"photo": None, "review": view})
        self.assertEqual(own_images.profile_photo(self.request("get", key=None)).status_code, 200)
        self.assertEqual(self.sent(), (("identity", "/internal/auth/profile-photo"),
                                       {"operation": "get", "access_token": "token"}))
        self.answer(201, {"photo": None, "review": view})
        self.assertEqual(own_images.profile_photo(self.request("put", {"asset_id": self.asset}, key=None))
                         .status_code, 201)
        self.assertEqual(self.sent()[1], {"operation": "submit", "asset_id": self.asset, "access_token": "token"})
        self.answer(200, {"photo": None, "review": None})
        self.assertEqual(own_images.profile_photo(self.request("delete", key=None)).status_code, 200)
        self.assertEqual(self.sent()[1]["operation"], "remove")
        for bad in ({"photo": view, "review": None}, {"photo": None, "review": {**view, "account_id": "x"}},
                    {"photo": None, "review": {**view, "reason_code": "spam"}}, {"photo": None}):
            self.answer(200, bad)
            self.assertEqual(own_images.profile_photo(self.request("get", key=None)).status_code, 503, bad)

    def test_coded_refusals_pass_through_and_everything_else_is_unavailable(self):
        for code, body, expected in ((409, {"detail": "x", "code": "image_not_ready"}, 409),
                                     (404, {"detail": "not_found", "code": "not_found"}, 404),
                                     (401, {"detail": "Invalid session"}, 401),
                                     (409, {"detail": "x", "code": "Bad Code"}, 503),
                                     (503, {"detail": "x", "code": "unavailable"}, 503),
                                     (500, {"detail": "x", "code": "boom"}, 503)):
            self.peer.side_effect = refused(code, body)
            response = own_images.profile_photo(self.request("put", {"asset_id": self.asset}, key=None))
            self.assertEqual(response.status_code, expected, (code, body))
        self.peer.side_effect = OSError
        self.assertEqual(own_images.profile_photo(self.request("get", key=None)).status_code, 503)

    def test_only_a_signed_in_viewer_or_creator_reaches_a_peer(self):
        for role in ("moderator", "administrator"):
            with patch("service.own_images.authenticated_actor", return_value=(self.account, role)):
                self.assertEqual(own_images.profile_photo(self.request("get", key=None)).status_code, 403)
        with patch("service.own_images.authenticated_actor",
                   return_value=JsonResponse({"detail": "Unauthorized"}, status=401)):
            self.assertEqual(own_images.image_assets(self.request("post", self.intent())).status_code, 401)
        self.assertEqual(own_images.profile_photo(self.request("get", key=None, token=None)).status_code, 401)
        self.assertEqual(own_images.profile_photo(self.request("put", {"asset_id": "me"}, key=None)).status_code, 400)
        self.peer.assert_not_called()

    def test_a_photo_link_is_asked_of_identity_by_id_and_size_and_checked(self):
        photo = str(uuid4())
        link = {"url": "https://images.example/p?sig=1", "expires_in": 300}
        self.answer(200, link)
        response = own_images.profile_photo_link(self.request("get", key=None), photo)
        self.assertEqual((response.status_code, json.loads(response.content)), (200, link))
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.sent(), (("identity", "/internal/auth/profile-photo"), {
            "operation": "link", "derivative_id": photo, "variant": "small", "access_token": "token"}))
        factory = RequestFactory()
        auth = {"HTTP_AUTHORIZATION": "Bearer token"}
        own_images.profile_photo_link(factory.get("/x?size=medium", **auth), photo)
        self.assertEqual(self.sent()[1]["variant"], "medium")
        calls = self.peer.call_count
        for query in ("?size=large", "?size=small&size=medium", "?x=1"):
            self.assertEqual(own_images.profile_photo_link(factory.get("/x" + query, **auth), photo).status_code, 400)
        self.assertEqual(own_images.profile_photo_link(self.request("post", {}, key=None), photo).status_code, 405)
        self.assertEqual(self.peer.call_count, calls)
        for bad in ({"url": "http://plain", "expires_in": 300}, {**link, "expires_in": 0}, {**link, "extra": 1},
                    {**link, "expires_in": 86400}):
            self.answer(200, bad)
            self.assertEqual(own_images.profile_photo_link(self.request("get", key=None), photo).status_code, 503)
        self.peer.side_effect = refused(404, {"detail": "Photo not found", "code": "not_found"})
        self.assertEqual(own_images.profile_photo_link(self.request("get", key=None), photo).status_code, 404)


class OwnImageCapabilityTests(SimpleTestCase):
    @override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset())
    def test_staging_keeps_the_routes_closed(self):
        from service.capabilities import enabled

        self.assertFalse(enabled("images"))
        self.assertFalse(enabled("profile_photos"))

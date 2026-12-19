"""DOC-205 /me/consents at the edge: a session is required, the client sends only {granted, version}, and every
Identity answer is shape-checked before it reaches the app."""
import json
from unittest.mock import patch

from django.http import JsonResponse
from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve

from service import consents


def view(purpose="ads_delivery", **extra):
    return {"purpose": purpose, "granted": False, "policy_version": "2026-12-13", "version": 1, "recorded_at": None,
            "title": "Sponsored items", "status": "pending_legal_review", "wording_sha256": "a" * 64,
            "text": "# Sponsored items\n\nDRAFT.", **extra}


LIST = {"items": [view(), view("ads_measurement")], "next_cursor": None}


class ConsentGatewayTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def call(self, viewfn, method, body=None, token="t" * 40, path="/api/v1/me/consents", **kwargs):
        headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
        request = getattr(self.factory, method)(path, json.dumps(body) if body is not None else None,
                                                content_type="application/json", **headers)
        return viewfn(request, **kwargs)

    def test_routes_are_registered(self):
        self.assertIs(resolve("/api/v1/me/consents").func, consents.collection)
        self.assertIs(resolve("/api/v1/me/consents/ads_delivery").func, consents.item)

    def test_reading_needs_a_session_and_is_never_cached(self):
        with patch.object(consents, "_invoke", return_value=JsonResponse(LIST)) as invoke:
            response = self.call(consents.collection, "get")
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(invoke.call_args.args[:2], ("/internal/auth/consents",
                                                          {"access_token": "t" * 40, "operation": "get"}))
            invoke.reset_mock()
            self.assertEqual(self.call(consents.collection, "get", token=None).status_code, 401)
            for query in ("?cursor=x", "?limit=0", "?limit=101", "?limit=a", "?account_id=1", "?limit=1&limit=2"):
                with self.subTest(query):
                    self.assertEqual(self.call(consents.collection, "get", path="/api/v1/me/consents" + query)
                                     .status_code, 400)
            invoke.assert_not_called()
            self.assertEqual(self.call(consents.collection, "post").status_code, 405)

    def test_a_change_sends_only_the_path_purpose_and_the_two_fields(self):
        answer = view(granted=True, recorded_at="2026-12-13T10:00:00+00:00")
        with patch.object(consents, "_invoke", return_value=JsonResponse(answer)) as invoke:
            response = self.call(consents.item, "put", {"granted": True, "version": "2026-12-13"},
                                 purpose="ads_delivery")
            self.assertEqual(response.status_code, 200)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(invoke.call_args.args[1], {"access_token": "t" * 40, "operation": "set",
                                                        "purpose": "ads_delivery", "granted": True,
                                                        "version": "2026-12-13"})
            invoke.reset_mock()
            for body in ({"granted": "true", "version": "2026-12-13"}, {"granted": True},
                         {"granted": True, "version": ""}, {"granted": True, "version": "x" * 41},
                         {"granted": True, "version": "2026-12-13", "purpose": "ads_measurement"},
                         {"granted": True, "version": "2026-12-13", "evidence_id": "client"},
                         {"granted": True, "version": "2026-12-13", "account_id": "someone"}):
                with self.subTest(body):
                    self.assertEqual(self.call(consents.item, "put", body, purpose="ads_delivery").status_code, 400)
            self.assertEqual(self.call(consents.item, "put", {"granted": True, "version": "v"}, purpose="tracking")
                             .status_code, 400)
            self.assertEqual(self.call(consents.item, "put", {"granted": True, "version": "v"}, token=None,
                                       purpose="ads_delivery").status_code, 401)
            invoke.assert_not_called()

    def test_an_unexpected_identity_answer_is_never_passed_on(self):
        for bad in (view("ads_measurement"), {**view(), "account_id": "x"}, view(granted="yes"), view(version=0),
                    view(status="final"), view(wording_sha256="x"), view(text="")):
            with self.subTest(bad), patch.object(consents, "_invoke", return_value=JsonResponse(bad)):
                self.assertEqual(self.call(consents.item, "put", {"granted": True, "version": "v"},
                                           purpose="ads_delivery").status_code, 503)
        for bad in ({**LIST, "next_cursor": "x"}, {"items": [view(), view()], "next_cursor": None},
                    {"items": [{**view(), "extra": 1}], "next_cursor": None}, {"items": []}):
            with self.subTest(bad), patch.object(consents, "_invoke", return_value=JsonResponse(bad)):
                self.assertEqual(self.call(consents.collection, "get").status_code, 503)

    def test_only_the_outdated_version_code_passes_through(self):
        from io import BytesIO
        from urllib.error import HTTPError
        from service import accounts

        def refuse(code, body):
            def raiser(*args, **kwargs):
                raise HTTPError("https://identity/x", code, "x", {}, BytesIO(json.dumps(body).encode()))
            return raiser
        with patch.object(accounts, "signed_internal_request",
                          refuse(409, {"detail": "Newer", "code": "consent_version_outdated"})):
            response = accounts._invoke("/internal/auth/consents", {}, {200})
        self.assertEqual(json.loads(response.content), {"detail": "Newer", "code": "consent_version_outdated"})
        with patch.object(accounts, "signed_internal_request", refuse(409, {"detail": "No", "code": "other"})):
            self.assertEqual(json.loads(accounts._invoke("/internal/auth/consents", {}, {200}).content),
                             {"detail": "No"})

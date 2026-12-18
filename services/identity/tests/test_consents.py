"""DOC-205 P2ConsentState / DEC-P2-27 O5: opt-in per purpose, off by default, server-owned evidence, next-request
withdrawal, the purpose-limited Advertising read, and the privacy export."""
import hashlib
import json
import secrets
import uuid
from dataclasses import replace
from datetime import timedelta
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase
from django.utils import timezone

from service import access_export, accounts, consents, service_auth
from service.models import Account, ConsentRecord, LoginSession, PrivacyRequest, SecurityEvent

VERSION = consents.WORDINGS["ads_delivery"].version


class ConsentTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.account = Account.objects.create_user("c@example.test", secrets.token_urlsafe(24), "Cee")
        self.token = self.token_for(self.account)

    def token_for(self, account):
        session = LoginSession.objects.create(account=account, refresh_digest=secrets.token_hex(32),
                                              expires_at=timezone.now() + timedelta(days=1))
        return accounts._issue(session)["access_token"]

    def post(self, view, body, caller="gateway"):
        request = self.factory.post("/internal/x", json.dumps(body), content_type="application/json")
        if caller:
            request.service_caller = caller
        return view(request)

    def manage(self, caller="gateway", token=None, **body):
        return self.post(consents.manage, {"access_token": token or self.token, **body}, caller)

    def put(self, purpose="ads_delivery", granted=True, version=VERSION, **kwargs):
        return self.manage(operation="set", purpose=purpose, granted=granted, version=version, **kwargs)

    def read(self, account_id=None, purpose="ads_delivery", caller="advertising"):
        return self.post(consents.advertising_read, {"account_id": str(account_id or self.account.id),
                                                      "purpose": purpose}, caller)

    def test_wording_is_versioned_digested_and_pending_legal_review(self):
        self.assertEqual(set(consents.WORDINGS), {"ads_delivery", "ads_measurement"})
        for purpose, wording in consents.WORDINGS.items():
            raw = (consents.TEXTS / wording.file).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), wording.sha256)
            self.assertEqual(wording.status, "pending_legal_review")
            self.assertIn("PENDING LEGAL REVIEW", raw.decode())
            self.assertEqual(wording.revision, 1)
        broken = consents.WORDINGS["ads_delivery"]
        for bad in (replace(broken, file="consent-ads_delivery-draft.md"), replace(broken, status="final"),
                    replace(broken, purpose="tracking"), replace(broken, revision=0)):
            with self.subTest(bad), self.assertRaises(ImproperlyConfigured):
                consents._load((bad,))

    def test_every_purpose_is_off_by_default(self):
        response = self.manage(operation="get")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        data = json.loads(response.content)
        self.assertIsNone(data["next_cursor"])
        self.assertEqual([item["purpose"] for item in data["items"]], ["ads_delivery", "ads_measurement"])
        for item in data["items"]:
            self.assertFalse(item["granted"])
            self.assertIsNone(item["recorded_at"])
            self.assertEqual(item["policy_version"], VERSION)
            self.assertIn("PENDING LEGAL REVIEW", item["text"])
        self.assertEqual(json.loads(self.read().content), {"account_id": str(self.account.id),
                                                           "purpose": "ads_delivery", "granted": False,
                                                           "version": None})

    def test_grant_and_withdraw_write_server_owned_append_only_evidence(self):
        response = self.put()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(json.loads(response.content)["granted"])
        row = ConsentRecord.objects.get()
        wording = consents.WORDINGS["ads_delivery"]
        self.assertEqual((row.account_id, row.purpose, row.version, row.revision, row.wording_hash, row.source),
                         (self.account.id, "ads_delivery", VERSION, 1, wording.sha256, "consent_api"))
        self.assertTrue(SecurityEvent.objects.filter(kind="account.consent_changed", actor_id=self.account.id).exists())
        # The same choice again records nothing; the other purpose stays off.
        self.put()
        self.assertEqual(ConsentRecord.objects.count(), 1)
        self.assertEqual(json.loads(self.read().content)["version"], 1)
        self.assertFalse(json.loads(self.read(purpose="ads_measurement").content)["granted"])
        # Withdrawal is effective on the very next read.
        self.assertFalse(json.loads(self.put(granted=False).content)["granted"])
        self.assertFalse(json.loads(self.read().content)["granted"])
        self.assertEqual(ConsentRecord.objects.count(), 2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ConsentRecord.objects.filter(pk=row.pk).update(granted=False)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ConsentRecord.objects.filter(pk=row.pk).delete()

    def test_the_client_cannot_supply_evidence_purpose_or_an_old_version(self):
        for body in ({"operation": "set", "purpose": "ads_delivery", "granted": "true", "version": VERSION},
                     {"operation": "set", "purpose": "ads_delivery", "granted": True},
                     {"operation": "set", "purpose": "tracking", "granted": True, "version": VERSION},
                     {"operation": "set", "purpose": "ads_delivery", "granted": True, "version": VERSION,
                      "evidence_id": str(uuid.uuid4())},
                     {"operation": "set", "purpose": "ads_delivery", "granted": True, "version": VERSION,
                      "account_id": str(uuid.uuid4())},
                     {"operation": "get", "purpose": "ads_delivery"}, {"operation": "delete"}):
            with self.subTest(body):
                self.assertEqual(self.manage(**body).status_code, 400)
        outdated = self.put(version="2026-01-01")
        self.assertEqual((outdated.status_code, json.loads(outdated.content)["code"]),
                         (409, "consent_version_outdated"))
        # An enum purpose without published wording fails closed: nothing is granted by inference.
        for purpose in ("personalized_ads", "marketing_push", "marketing_email"):
            self.assertEqual(self.put(purpose=purpose).status_code, 503)
        self.assertFalse(ConsentRecord.objects.exists())

    def test_a_grant_against_an_older_wording_no_longer_counts(self):
        self.put()
        newer = replace(consents.WORDINGS["ads_delivery"], version="2027-01-01", revision=2, sha256="0" * 64)
        with patch.dict(consents.WORDINGS, {"ads_delivery": newer}):
            self.assertFalse(json.loads(self.read().content)["granted"])
            self.assertFalse(json.loads(self.manage(operation="get").content)["items"][0]["granted"])

    def test_only_the_signed_in_gateway_caller_manages_its_own_consent(self):
        self.assertEqual(self.manage(operation="get", caller="advertising").status_code, 403)
        self.assertEqual(self.manage(operation="get", caller=None).status_code, 403)
        self.assertEqual(self.manage(operation="get", token="x" * 40).status_code, 401)
        other = Account.objects.create_user("o@example.test", secrets.token_urlsafe(24), "Oh Other")
        self.put(token=self.token_for(other))
        self.assertFalse(json.loads(self.read().content)["granted"])
        self.assertTrue(json.loads(self.read(other.id).content)["granted"])
        LoginSession.objects.filter(account=self.account).update(revoked_at=timezone.now())
        self.assertEqual(self.put().status_code, 401)

    def test_consent_changes_have_an_abuse_bound(self):
        with patch.object(consents, "CHANGES_PER_HOUR", 2):
            self.assertEqual(self.put().status_code, 200)
            self.assertEqual(self.put(granted=False).status_code, 200)
            self.assertEqual(self.put().status_code, 429)
            self.assertEqual(self.put(granted=False).status_code, 200)  # unchanged: nothing recorded, not limited

    def test_the_advertising_read_is_service_bound_and_purpose_limited(self):
        self.put()
        self.assertEqual(self.read(caller="gateway").status_code, 403)
        self.assertEqual(self.read(caller="content").status_code, 403)
        self.assertEqual(self.read(caller=None).status_code, 403)
        for purpose in ("marketing_email", "personalized_ads", "tracking"):
            self.assertEqual(self.read(purpose=purpose).status_code, 400)
        for body in ({"account_id": "nope", "purpose": "ads_delivery"}, {"purpose": "ads_delivery"},
                     {"account_id": str(self.account.id), "purpose": "ads_delivery", "extra": 1}):
            self.assertEqual(self.post(consents.advertising_read, body, "advertising").status_code, 400)
        self.assertEqual(json.loads(self.read(uuid.uuid4()).content)["granted"], False)
        self.assertEqual(set(json.loads(self.read().content)), {"account_id", "purpose", "granted", "version"})
        self.assertTrue(service_auth._path_allowed("advertising", "/internal/consents/advertising"))
        self.assertFalse(service_auth._path_allowed("advertising", "/internal/auth/consents"))

    def test_an_inactive_or_erasing_account_is_never_granted(self):
        self.put()
        PrivacyRequest.objects.create(account=self.account, kind=PrivacyRequest.Kind.DELETION,
                                      status=PrivacyRequest.Status.PROCESSING)
        self.assertFalse(json.loads(self.read().content)["granted"])
        PrivacyRequest.objects.all().delete()
        Account.objects.filter(pk=self.account.pk).update(is_active=False)
        self.assertFalse(json.loads(self.read().content)["granted"])

    def test_the_privacy_export_carries_every_consent_record(self):
        self.put()
        self.put(granted=False)
        other = Account.objects.create_user("o@example.test", secrets.token_urlsafe(24), "Oh Other")
        self.put(purpose="ads_measurement", token=self.token_for(other))
        records = access_export.identity_part(self.account)["consent_records"]
        self.assertEqual([(r["purpose"], r["granted"]) for r in records],
                         [("ads_delivery", True), ("ads_delivery", False)])
        self.assertEqual(set(records[0]), {"evidence_id", "purpose", "granted", "version", "revision",
                                           "wording_hash", "source", "recorded_at"})

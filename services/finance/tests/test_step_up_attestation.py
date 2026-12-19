"""SEC-02 (ADR-SEC-002): Finance acts on a relayed step-up only when Identity's signature covers it exactly."""
import base64
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.test import SimpleTestCase, override_settings

from service import authority, step_up_attestation
from service.event_signing import canonical
from service.models import FinanceGrantChange

from .support import ADMIN_1
from .test_staff_api import ALICE, KEY_1, StaffApiTests, attest

# The vector Identity's own tests produce (services/identity/tests/test_step_up_attestation.py): a public test seed.
VECTOR_SEED = bytes(range(32))
VECTOR_STEP_UP = {"account_id": "00000000-0000-0000-0000-0000000000a1", "purpose": "finance.period_close_request",
                  "resource_id": "00000000-0000-0000-0000-0000000000c1", "action_digest": "ab" * 32}
VECTOR_SIGNATURE = "FL6MoINVxAfMaqUZHaaH4FlJStJK2qavVZW_gtw-zaPQmVoh2HtKPYm9ePiVLvKbs30BrEXbPm_8N81a65hWAA"  # pragma: allowlist secret (a public test-vector signature)
VECTOR = {"v": 1, "key_id": "identity-step-up-1", "issued_at": "2026-12-19T12:00:00+00:00", "role": "administrator",
          "mfa_verified": True, "signature": VECTOR_SIGNATURE}
VECTOR_NOW = datetime(2026, 12, 19, 12, 1, tzinfo=timezone.utc)


def trust_file(directory, keys):
    path = Path(directory) / "step_up_trust.json"
    path.write_text(json.dumps({"identity": {key_id: base64.b64encode(
        key.public_key().public_bytes_raw()).decode() for key_id, key in keys.items()}}))
    return str(path)


def identity_sign(key, step_up, *, key_id="k1", role="administrator", mfa=True, audience="finance", now=None):
    """What Identity attaches (services/identity/service/step_up_attestation.py attest), built independently here."""
    issued_at = (now or datetime.now(timezone.utc)).isoformat()
    claims = {"v": 1, "type": "identity.step_up_attestation", "key_id": key_id, "issued_at": issued_at,
              "audience": audience, "role": role, "mfa_verified": mfa, **step_up}
    signature = base64.urlsafe_b64encode(key.sign(canonical(claims))).decode().rstrip("=")
    return {"v": 1, "key_id": key_id, "issued_at": issued_at, "role": role, "mfa_verified": mfa,
            "signature": signature}


class VerifyTests(SimpleTestCase):
    def setUp(self):
        self.directory = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.directory, True)
        self.key = Ed25519PrivateKey.generate()
        patcher = patch.dict(os.environ, {step_up_attestation.TRUST_FILE: trust_file(self.directory, {"k1": self.key})})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.step_up = dict(VECTOR_STEP_UP)

    def verify(self, attestation, step_up=None, role="administrator", mfa=True):
        step_up_attestation.verify(attestation, step_up or self.step_up, role=role, mfa_verified=mfa)

    def test_identitys_own_vector_verifies(self):
        with patch.dict(os.environ, {step_up_attestation.TRUST_FILE: trust_file(
                self.directory, {"identity-step-up-1": Ed25519PrivateKey.from_private_bytes(VECTOR_SEED)})}):
            step_up_attestation.verify(VECTOR, VECTOR_STEP_UP, role="administrator", mfa_verified=True, now=VECTOR_NOW)
            with self.assertRaises(step_up_attestation.Unattested):
                step_up_attestation.verify(VECTOR, dict(VECTOR_STEP_UP, action_digest="cd" * 32),
                                           role="administrator", mfa_verified=True, now=VECTOR_NOW)

    def test_a_valid_attestation_passes_and_any_altered_binding_fails(self):
        self.verify(identity_sign(self.key, self.step_up))
        good = identity_sign(self.key, self.step_up)
        for label, step_up in (("account", dict(self.step_up, account_id="00000000-0000-0000-0000-0000000000a2")),
                               ("purpose", dict(self.step_up, purpose="finance.period_close_approval")),
                               ("resource", dict(self.step_up, resource_id="00000000-0000-0000-0000-0000000000c2")),
                               ("action", dict(self.step_up, action_digest="cd" * 32))):
            with self.subTest(label), self.assertRaises(step_up_attestation.Unattested):
                self.verify(good, step_up)

    def test_forged_foreign_stale_or_mismatched_attestations_are_refused(self):
        forged = identity_sign(Ed25519PrivateKey.generate(), self.step_up)  # e.g. a Gateway with its own key
        old = identity_sign(self.key, self.step_up, now=datetime.now(timezone.utc) - timedelta(seconds=301))
        future = identity_sign(self.key, self.step_up, now=datetime.now(timezone.utc) + timedelta(seconds=120))
        cases = {"forged": (forged, {}), "other audience": (identity_sign(self.key, self.step_up, audience="events"), {}),
                 "unknown key": (identity_sign(self.key, self.step_up, key_id="k2"), {}),
                 "stale": (old, {}), "future": (future, {}),
                 "role differs": (identity_sign(self.key, self.step_up, role="moderator"), {}),
                 "envelope role differs": (identity_sign(self.key, self.step_up), {"role": "moderator"}),
                 "no MFA": (identity_sign(self.key, self.step_up, mfa=False), {"mfa": False}),
                 "altered role field": (dict(identity_sign(self.key, self.step_up), role="moderator"),
                                        {"role": "moderator"}),
                 "extra field": (dict(identity_sign(self.key, self.step_up), extra=1), {}),
                 "not an object": ("signature", {})}
        for label, (attestation, kwargs) in cases.items():
            with self.subTest(label), self.assertRaises(step_up_attestation.Unattested):
                self.verify(attestation, **kwargs)

    @override_settings(FINANCE_STEP_UP_ATTESTATION_REQUIRED=True)
    def test_required_means_a_step_up_without_identitys_signature_is_refused(self):
        with self.assertRaises(step_up_attestation.Unattested):
            self.verify(None)

    @override_settings(FINANCE_STEP_UP_ATTESTATION_REQUIRED=False)
    def test_a_present_attestation_is_verified_even_when_not_required(self):
        self.verify(None)  # local development without a trust file keeps the Gateway-attested behaviour
        with patch.dict(os.environ, {step_up_attestation.TRUST_FILE: ""}), \
                self.assertRaises(step_up_attestation.Unattested):
            self.verify(identity_sign(self.key, self.step_up))


@override_settings(FINANCE_STEP_UP_ATTESTATION_REQUIRED=True)
class StaffApiAttestationTests(StaffApiTests):
    """The staff API with attestations required: the existing staff journeys still hold when Identity signs."""

    def setUp(self):
        super().setUp()
        directory = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, directory, True)
        self.identity_key = Ed25519PrivateKey.generate()
        patcher = patch.dict(os.environ, {step_up_attestation.TRUST_FILE: trust_file(directory, {"k1": self.identity_key})})
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, operation, data, *, step_up=None, role="administrator", mfa=True, **kwargs):
        if isinstance(step_up, dict) and "attestation" not in step_up and not getattr(self, "unsigned", False):
            step_up = dict(step_up, attestation=identity_sign(self.identity_key, step_up))
        return super().call(operation, data, step_up=step_up, role=role, mfa=mfa, **kwargs)

    def test_a_gateway_attested_step_up_without_identitys_signature_changes_nothing(self):
        self.unsigned = True
        self.assertEqual(self.grant_request(), (403, {"detail": "Finance staff request refused",
                                                      "code": "step_up_required"}))
        data = {"action": "grant", "account_id": str(ALICE), "grant": "fin_preparer", "environment": "sandbox",
                "reason_code": "onboarding"}
        proof = attest(ADMIN_1, authority.REQUEST_PURPOSE, ALICE, data)
        forged = dict(proof, attestation=identity_sign(Ed25519PrivateKey.generate(), proof))
        self.assertEqual(self.call("staff_grant_change_request", data, key=KEY_1, step_up=forged)[1]["code"],
                         "step_up_required")
        self.assertFalse(FinanceGrantChange.objects.exists())
        self.unsigned = False
        self.assertEqual(self.grant_request()[0], 202)

"""SEC-02 (ADR-SEC-002): Identity signs the Finance step-up it consumed; the Gateway can relay but not forge it."""
import base64
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.test import TestCase

from service import step_up, step_up_attestation
from service.models import StepUpProof

from .test_step_up import FinanceStaffStepUpTests, StepUpTests

# A fixed public test seed (never a deployment key) so that Finance's tests can verify the exact bytes Identity signs:
# services/finance/tests/test_step_up_attestation.py holds the same vector.
VECTOR_SEED = bytes(range(32))
VECTOR_CLAIMS = {"account_id": "00000000-0000-0000-0000-0000000000a1", "purpose": "finance.period_close_request",
                 "audience": "finance", "resource_id": "00000000-0000-0000-0000-0000000000c1",
                 "action_digest": "ab" * 32, "role": "administrator", "mfa_verified": True}
VECTOR_TIME = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)
VECTOR_SIGNATURE = "FL6MoINVxAfMaqUZHaaH4FlJStJK2qavVZW_gtw-zaPQmVoh2HtKPYm9ePiVLvKbs30BrEXbPm_8N81a65hWAA"  # pragma: allowlist secret (a public test-vector signature)


def key_file(directory, seed, key_id="identity-step-up-1"):
    path = Path(directory) / "step_up_key.json"
    path.write_text(json.dumps({"key_id": key_id, "private_key": base64.b64encode(seed).decode()}))
    return str(path)


class StepUpAttestationTests(TestCase):
    PURPOSE = FinanceStaffStepUpTests.PURPOSE
    setUp, post, issue, consume, proof = (StepUpTests.setUp, StepUpTests.post, StepUpTests.issue, StepUpTests.consume,
                                         StepUpTests.proof)
    action = FinanceStaffStepUpTests.action

    def finance_consume(self, environment):
        digest = self.action({"period_id": self.resource})
        proof = json.loads(self.issue(purpose=self.PURPOSE, action_digest=digest).content)["step_up_token"]
        with patch.dict(os.environ, environment):
            return digest, self.consume(proof, purpose=self.PURPOSE, audience="finance", action_digest=digest)

    def test_a_consumed_finance_proof_carries_identitys_signature_over_what_identity_verified(self):
        seed = os.urandom(32)
        with tempfile.TemporaryDirectory() as directory:
            digest, response = self.finance_consume({step_up_attestation.KEY_FILE: key_file(directory, seed)})
        self.assertEqual(response.status_code, 200)
        answer = json.loads(response.content)
        attestation = answer.pop("attestation")
        self.assertEqual(answer, {"account_id": str(self.account.id), "purpose": self.PURPOSE,
                                  "resource_id": self.resource, "action_digest": digest})  # the existing format
        self.assertEqual(set(attestation), {"v", "key_id", "issued_at", "role", "mfa_verified", "signature"})
        self.assertEqual((attestation["role"], attestation["mfa_verified"]), (self.account.role, False))
        claims = {**answer, "audience": "finance", "key_id": attestation["key_id"],
                  "issued_at": attestation["issued_at"], "role": attestation["role"],
                  "mfa_verified": attestation["mfa_verified"]}
        signature = base64.urlsafe_b64decode(attestation["signature"] + "==")
        public = Ed25519PrivateKey.from_private_bytes(seed).public_key()
        public.verify(signature, step_up_attestation.signed_bytes(claims))  # raises if not Identity's signature
        with self.assertRaises(Exception):
            public.verify(signature, step_up_attestation.signed_bytes(dict(claims, resource_id=None)))

    def test_without_a_key_nothing_is_signed_and_other_purposes_are_never_attested(self):
        os.environ.pop(step_up_attestation.KEY_FILE, None)
        _, response = self.finance_consume({})
        self.assertNotIn("attestation", json.loads(response.content))
        with tempfile.TemporaryDirectory() as directory, \
                patch.dict(os.environ, {step_up_attestation.KEY_FILE: key_file(directory, os.urandom(32))}):
            answer = json.loads(self.consume(self.proof()).content)  # a Business proof
        self.assertNotIn("attestation", answer)
        self.assertEqual(step_up_attestation.ATTESTED_PURPOSES, step_up.FINANCE_STAFF_PURPOSES)

    def test_an_unusable_key_answers_503_and_does_not_burn_the_proof(self):
        with tempfile.TemporaryDirectory() as directory:
            bad = Path(directory) / "bad.json"
            bad.write_text(json.dumps({"key_id": "k1", "private_key": "short"}))
            _, response = self.finance_consume({step_up_attestation.KEY_FILE: str(bad)})
        self.assertEqual(response.status_code, 503)
        self.assertIsNone(StepUpProof.objects.get().used_at)

    def test_the_shared_vector_matches_finance(self):
        attestation = step_up_attestation.attest(
            ("identity-step-up-1", Ed25519PrivateKey.from_private_bytes(VECTOR_SEED)), now=VECTOR_TIME,
            **VECTOR_CLAIMS)
        self.assertEqual(attestation["signature"], VECTOR_SIGNATURE)

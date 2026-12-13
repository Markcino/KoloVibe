"""Signed domain-v1 test messages for Finance's inbox. Keys are generated per test run; nothing here is a real key."""
import base64
import json
import os
import uuid
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from service import event_signing, inbox

PRODUCERS = ("advertising", "points", "events", "engagement")


def keypair(key_id):
    private = Ed25519PrivateKey.generate()
    seed = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                 serialization.NoEncryption())
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {"key_id": key_id, "private_key": base64.b64encode(seed).decode()}, base64.b64encode(public).decode()


class SignedEvents:
    """Mixin: trusts a fresh key for each producer for the length of the test and builds signed messages."""

    def setUp(self):
        super().setUp()
        self.keys = {name: keypair(f"{name}-test") for name in PRODUCERS}
        trust = {name: {key["key_id"]: public} for name, (key, public) in self.keys.items()}
        patcher = patch.dict(os.environ, {"KOLOVIBE_EVENT_TRUST": json.dumps(trust)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def message(self, event_type, data, *, producer, audience="finance", signer=None, event_id=None):
        """[event_id, event_type, envelope, signature] as the consumer task receives them."""
        envelope = event_signing.domain_envelope(event_id or uuid.uuid4(), event_type, producer=producer,
                                                 aggregate_id=uuid.uuid4(), aggregate_version=1, data=data)
        with patch.dict(os.environ, {"KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(self.keys[signer or producer][0])}):
            signature = event_signing.sign(envelope["event_id"], event_type, envelope, producer=producer,
                                           audience=audience)
        return [envelope["event_id"], event_type, envelope, signature]

    def invoice(self, amount="12.34", currency="USD", invoice_id=None, **options):
        data = {"invoice_id": str(invoice_id or uuid.uuid4()), "fact_set_id": str(uuid.uuid4()),
                "fact_set_hash": "cd" * 32, "money": {"amount": amount, "currency": currency}}
        return self.message(inbox.INVOICE_ISSUED, data, producer=options.pop("producer", "advertising"), **options)

    def points_snapshot_event(self, snapshot_id, period_id, snapshot_hash, rule_version="points_rules_v1",
                              **options):
        """The pre-O11 Points announcement, which Finance no longer accepts (DEC-P2-27 O11)."""
        data = {"snapshot_id": str(snapshot_id), "period_id": str(period_id), "rule_version": rule_version,
                "snapshot_hash": snapshot_hash}
        return self.message("kolovibe.points.eligible_snapshot.finalized.v1", data,
                            producer=options.pop("producer", "points"), **options)

    def snapshot_event(self, snapshot_id, period, snapshot_hash, rule_version="qualified_views_v1", **options):
        data = {"snapshot_id": str(snapshot_id), "period": period, "rule_version": rule_version,
                "snapshot_hash": snapshot_hash}
        return self.message(inbox.VIEWS_SNAPSHOT_FINALIZED, data, producer=options.pop("producer", "engagement"),
                            **options)

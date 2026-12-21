"""DEC-P2-21 item 4: signed domain-v1 messages on the 21 legacy RabbitMQ routes (service/event_signing.py).

Checks that every service carries the same signing code, that every producer signs through it and every consumer
verifies before doing anything, and the signing rules themselves: audience binding, producer allowlists, key rotation,
tampering, clock skew and the bounded, per-route legacy acceptance.
"""
import ast
import base64
import importlib.util
import json
import os
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
SERVICES = (
    "identity", "engagement", "creators", "moderation", "content", "business",
    "points", "finance", "events", "advertising",
)
# Services that publish the legacy routes through service/events.py (Finance and Events publish domain-v1 only).
LEGACY_PRODUCERS = ("identity", "engagement", "creators", "moderation", "content", "business", "points")
CONSUMERS = {"identity": "celery_app.py", "engagement": "celery_app.py", "creators": "celery_app.py",
             "moderation": "celery_app.py", "content": "media_tasks.py", "business": "celery_app.py",
             "points": "celery_app.py"}

_spec = importlib.util.spec_from_file_location("event_signing", ROOT / "services/identity/service/event_signing.py")
signing = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(signing)


def keypair(key_id):
    private = Ed25519PrivateKey.generate()
    seed = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                 serialization.NoEncryption())
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return ({"key_id": key_id, "private_key": base64.b64encode(seed).decode()},
            base64.b64encode(public).decode())


class SharedCodeTests(unittest.TestCase):
    def test_every_service_carries_the_same_copy(self):
        copies = {s: (ROOT / "services" / s / "service/event_signing.py").read_text() for s in SERVICES}
        self.assertEqual(len(set(copies.values())), 1, "event_signing.py drifted between services")

    def test_every_producer_signs_through_wire_args(self):
        for service in LEGACY_PRODUCERS:
            text = (ROOT / "services" / service / "service/events.py").read_text()
            with self.subTest(service=service):
                if service == "identity":
                    self.assertIn("domain_wire_args(envelope, audience=service)", text)
                    self.assertIn("wire_args(ident, event_type, payload, producer=SERVICE, audience=service)", text)
                    self.assertNotIn("args=[str(ident)", text)
                    continue
                if service == "engagement":
                    # D-08: the message is prepared before the publish, so a preparation failure is the event's own.
                    self.assertIn('return domain_wire_args(payload, audience="identity")', text)
                    self.assertIn('return domain_wire_args(payload, audience="finance")', text)
                    self.assertIn('return wire_args(ident, event_type, payload, producer=SERVICE', text)
                    self.assertIn("args = _message_args(ident, event_type, payload)", text)
                    self.assertIn("args=args,", text)
                    self.assertNotIn("args=[str(ident)", text)
                    continue
                # FP-NT: an ids-only domain-v1 fact is always signed, through domain_wire_args.
                # Engagement's views snapshot (DEC-P2-27 O11) is a domain-v1 fact signed for Finance alone.
                self.assertRegex(text, r'args=(domain_wire_args\(payload, audience="identity"\) if event_type in '
                                       r'NOTIFY_TYPES else\s+)?(domain_wire_args\(payload, audience="finance"\) if '
                                       r'event_type == VIEWS_SNAPSHOT_FINALIZED else\s+)?'
                                       r'wire_args\(ident, event_type, payload, producer=SERVICE')
                self.assertNotIn("args=[str(ident)", text)

    def test_every_consumer_verifies_before_anything_else(self):
        for service, name in CONSUMERS.items():
            tree = ast.parse((ROOT / "services" / service / "service" / name).read_text())
            task = next(node for node in ast.walk(tree)
                        if isinstance(node, ast.FunctionDef) and node.name == "receive_event")
            with self.subTest(service=service):
                self.assertEqual([a.arg for a in task.args.args], ["event_id", "event_type", "payload", "signature"])
                calls = [node for node in ast.walk(task) if isinstance(node, ast.Call)
                         and getattr(node.func, "id", None) == "verify"]
                self.assertEqual(len(calls), 1)
                audience = next(k.value.value for k in calls[0].keywords if k.arg == "audience")
                self.assertEqual(audience, service)
                # Nothing but imports, constants and the payload shape check may run before verification.
                for statement in task.body:
                    if any(node is calls[0] for node in ast.walk(statement)):
                        break
                    self.assertIsInstance(statement, (ast.Expr, ast.ImportFrom, ast.Import, ast.Assign, ast.If))
                    if isinstance(statement, ast.If):
                        self.assertIsInstance(statement.body[0], ast.Raise)


class SigningTests(unittest.TestCase):
    def setUp(self):
        self.identity_key, self.identity_public = keypair("identity-2026-12")
        self.env = {"KOLOVIBE_ENV": "local", "KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(self.identity_key),
                    "KOLOVIBE_EVENT_TRUST": json.dumps({"identity": {"identity-2026-12": self.identity_public}})}
        patcher = patch.dict(os.environ, self.env, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("KOLOVIBE_EVENT_PUBLISH_MODE", "KOLOVIBE_LEGACY_EVENT_TYPES", "KOLOVIBE_EVENT_SIGNING_KEY_FILE",
                     "KOLOVIBE_EVENT_TRUST_FILE"):
            os.environ.pop(name, None)
        self.event_id, self.payload = str(uuid.uuid4()), {"request_id": str(uuid.uuid4()), "service": "creators"}
        self.rules = {"privacy.erasure_requested": frozenset({"identity"})}

    def signed(self, **changes):
        signature = signing.sign(self.event_id, "privacy.erasure_requested", self.payload, producer="identity",
                                 audience="creators")
        return {**signature, **changes}

    def check(self, signature, payload=None, event_type="privacy.erasure_requested", audience="creators", **kwargs):
        return signing.verify(self.event_id, event_type, self.payload if payload is None else payload, signature,
                              audience=audience, producers=self.rules, **kwargs)

    def test_a_signed_message_verifies_and_names_its_producer(self):
        self.assertEqual(self.check(self.signed()), "identity")

    def test_tampering_with_any_signed_field_is_refused(self):
        signature = self.signed()
        for case in ({"payload": {**self.payload, "service": "business"}},
                     {"event_type": "privacy.export_requested"}, {"audience": "business"}):
            rules = dict(self.rules, **{"privacy.export_requested": frozenset({"identity"})})
            with self.subTest(case=case), self.assertRaises(signing.UnverifiedEvent):
                signing.verify(self.event_id, case.get("event_type", "privacy.erasure_requested"),
                               case.get("payload", self.payload), signature, audience=case.get("audience", "creators"),
                               producers=rules)
        with self.assertRaises(signing.UnverifiedEvent):
            signing.verify(str(uuid.uuid4()), "privacy.erasure_requested", self.payload, signature,
                           audience="creators", producers=self.rules)
        for change in ({"issued_at": datetime.now(timezone.utc).isoformat()}, {"key_id": "other"},
                       {"signature": signature["signature"][:-4] + "AAAA"}, {"v": 2}):
            with self.subTest(change=change), self.assertRaises(signing.UnverifiedEvent):
                self.check({**signature, **change})

    def test_a_producer_the_consumer_does_not_allow_is_refused_even_with_a_valid_key(self):
        business_key, business_public = keypair("business-1")
        trust = {"identity": {"identity-2026-12": self.identity_public}, "business": {"business-1": business_public}}
        with patch.dict(os.environ, {"KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(business_key),
                                     "KOLOVIBE_EVENT_TRUST": json.dumps(trust)}):
            forged = signing.sign(self.event_id, "privacy.erasure_requested", self.payload, producer="business",
                                  audience="creators")
            with self.assertRaises(signing.UnverifiedEvent):
                self.check(forged)
            # Claiming to be Identity with Business's key fails on the key, not on trust of the field.
            with self.assertRaises(signing.UnverifiedEvent):
                self.check({**forged, "producer": "identity"})

    def test_a_rotation_overlap_accepts_both_keys_and_removal_refuses_the_old_one(self):
        old = self.signed()
        new_key, new_public = keypair("identity-2027-01")
        both = {"identity": {"identity-2026-12": self.identity_public, "identity-2027-01": new_public}}
        with patch.dict(os.environ, {"KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(new_key),
                                     "KOLOVIBE_EVENT_TRUST": json.dumps(both)}):
            new = self.signed()
            self.assertEqual((self.check(old), self.check(new)), ("identity", "identity"))
        with patch.dict(os.environ, {"KOLOVIBE_EVENT_TRUST": json.dumps({"identity": {"identity-2027-01": new_public}})}):
            self.assertEqual(self.check(new), "identity")
            with self.assertRaises(signing.UnverifiedEvent):
                self.check(old)

    def test_clock_skew_is_bounded_in_the_future_only(self):
        later = datetime.now(timezone.utc) + timedelta(minutes=10)
        future = signing.sign(self.event_id, "privacy.erasure_requested", self.payload, producer="identity",
                              audience="creators", now=later)
        with self.assertRaises(signing.UnverifiedEvent):
            self.check(future)
        past = signing.sign(self.event_id, "privacy.erasure_requested", self.payload, producer="identity",
                            audience="creators", now=datetime.now(timezone.utc) - timedelta(days=2))
        self.assertEqual(self.check(past), "identity")  # a delayed delivery is fine; the inbox stops replays

    def test_unsigned_messages_are_accepted_only_on_listed_legacy_routes(self):
        default = ("privacy.erasure_requested",)
        self.assertIsNone(self.check(None, legacy_default=default))
        with self.assertRaises(signing.UnverifiedEvent):
            self.check(None)
        with patch.dict(os.environ, {"KOLOVIBE_LEGACY_EVENT_TYPES": "none"}):
            with self.assertRaises(signing.UnverifiedEvent):
                self.check(None, legacy_default=default)
            self.assertEqual(self.check(self.signed(), legacy_default=default), "identity")
        with patch.dict(os.environ, {"KOLOVIBE_LEGACY_EVENT_TYPES": "privacy.export_requested"}):
            with self.assertRaises(signing.UnverifiedEvent):
                self.check(None, legacy_default=default)
        with patch.dict(os.environ, {"KOLOVIBE_LEGACY_EVENT_TYPES": "Bad Type"}), self.assertRaises(RuntimeError):
            self.check(None, legacy_default=default)

    def test_publish_mode_chooses_the_wire_form(self):
        legacy = signing.wire_args(self.event_id, "privacy.erasure_requested", self.payload, producer="identity",
                                   audience="creators")
        self.assertEqual(legacy, [self.event_id, "privacy.erasure_requested", self.payload])
        with patch.dict(os.environ, {"KOLOVIBE_EVENT_PUBLISH_MODE": "signed"}):
            args = signing.wire_args(self.event_id, "privacy.erasure_requested", self.payload, producer="identity",
                                     audience="creators")
            self.assertEqual(len(args), 4)
            self.assertEqual(self.check(args[3]), "identity")
            self.assertNotIn("private", json.dumps(args))
        with patch.dict(os.environ, {"KOLOVIBE_EVENT_PUBLISH_MODE": "sometimes"}), self.assertRaises(RuntimeError):
            signing.wire_args(self.event_id, "privacy.erasure_requested", self.payload, producer="identity",
                              audience="creators")

    def test_without_keys_signing_fails_closed_and_inline_keys_are_local_only(self):
        with patch.dict(os.environ, {"KOLOVIBE_ENV": "staging"}):
            with self.assertRaises(RuntimeError):
                self.signed()
            with self.assertRaises(signing.UnverifiedEvent):
                with patch.dict(os.environ, {"KOLOVIBE_ENV": "local"}):
                    signature = self.signed()
                self.check(signature)

    def test_the_signature_is_not_a_payload_field_and_the_payload_is_unchanged(self):
        args = None
        with patch.dict(os.environ, {"KOLOVIBE_EVENT_PUBLISH_MODE": "signed"}):
            args = signing.wire_args(self.event_id, "privacy.erasure_requested", self.payload, producer="identity",
                                     audience="creators")
        self.assertEqual(args[2], self.payload)
        self.assertEqual(set(args[3]), signing.SIGNATURE_FIELDS)


class DomainEnvelopeTests(unittest.TestCase):
    """FP-NT: ids-only domain-v1 facts are always signed, and the envelope must agree with what was signed."""

    def setUp(self):
        self.key, public = keypair("engagement-1")
        env = {"KOLOVIBE_ENV": "local", "KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(self.key),
               "KOLOVIBE_EVENT_TRUST": json.dumps({"engagement": {"engagement-1": public}})}
        patcher = patch.dict(os.environ, env, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("KOLOVIBE_EVENT_PUBLISH_MODE", None)  # legacy mode: domain facts are signed regardless
        self.kind = "kolovibe.engagement.follow.created.v1"
        self.rules = {self.kind: frozenset({"engagement"})}
        self.envelope = signing.domain_envelope(uuid.uuid4(), self.kind, producer="engagement",
                                                aggregate_id=uuid.uuid4(), aggregate_version=1,
                                                data={"follower_id": str(uuid.uuid4()), "creator_id": str(uuid.uuid4())})

    def check(self, args):
        return signing.verify_domain(*args, audience="identity", producers=self.rules)

    def test_a_fact_round_trips_and_matches_its_catalogue_schema(self):
        import yaml
        from jsonschema import Draft202012Validator, FormatChecker

        args = signing.domain_wire_args(self.envelope, audience="identity")
        self.assertEqual(self.check(args), "engagement")
        catalogue = yaml.safe_load((ROOT / "packages/contracts/events/catalogue.yaml").read_text())
        schema = catalogue["schemas"]["kolovibe_engagement_follow_created_v1"]
        Draft202012Validator(schema, format_checker=FormatChecker()).validate(self.envelope)

    def test_unsigned_or_inconsistent_facts_are_refused(self):
        args = signing.domain_wire_args(self.envelope, audience="identity")
        with self.assertRaises(signing.UnverifiedEvent):
            self.check(args[:3] + [None])
        with self.assertRaises(signing.UnverifiedEvent):
            signing.verify_domain(*args, audience="engagement", producers=self.rules)
        # A body that disagrees with its own hash, even when re-signed, is refused.
        forged = {**self.envelope, "data": {**self.envelope["data"], "creator_id": str(uuid.uuid4())}}
        resigned = [forged["event_id"], self.kind, forged,
                    signing.sign(forged["event_id"], self.kind, forged, producer="engagement", audience="identity")]
        with self.assertRaises(signing.UnverifiedEvent):
            self.check(resigned)
        for change in ({"aggregate_version": 0}, {"aggregate_version": True}, {"producer": "creators"},
                       {"occurred_at": "2026-12-02T10:00:00"}, {"extra": 1}):
            bad = {**self.envelope, **change}
            signed = [bad["event_id"], self.kind, bad,
                      signing.sign(bad["event_id"], self.kind, bad, producer="engagement", audience="identity")]
            with self.subTest(change=change), self.assertRaises(signing.UnverifiedEvent):
                self.check(signed)

    def test_the_notification_worker_verifies_a_signed_fact_first(self):
        tree = ast.parse((ROOT / "services/identity/service/notify_worker.py").read_text())
        task = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                    and node.name == "receive_event")
        self.assertEqual([a.arg for a in task.args.args], ["event_id", "event_type", "payload", "signature"])
        calls = [node.func.id for node in ast.walk(task) if isinstance(node, ast.Call) and hasattr(node.func, "id")]
        self.assertEqual(calls[0], "verify_domain")
        self.assertNotIn("verify", calls)  # never the legacy path that may accept unsigned messages

    def test_proposed_notification_keys_match_the_staging_policy(self):
        import sys

        sys.path.insert(0, str(ROOT / "services"))
        try:
            from staging_runtime import capabilities as policy
        finally:
            sys.path.pop(0)
        source = (ROOT / "scripts/ops/generate_r1_secrets.py").read_text()
        tree = ast.parse(source)
        keys = ast.literal_eval(next(node.value for node in tree.body if isinstance(node, ast.Assign)
                                     and getattr(node.targets[0], "id", None) == "PROPOSED_NOTIFY_SERVICE_KEYS"))
        built = {(caller, receiver) for (caller, cap), receivers in policy.RECEIVER_PEERS.items()
                 if cap == "notifications" for receiver in receivers}
        self.assertLessEqual(built, set(keys))
        self.assertEqual(set(keys) - built, {("content", "creators")})  # the next batch's Content facts


class FinanceToEventsTests(unittest.TestCase):
    """Issue 383: Finance's payment facts reach Events only signed, for Events, and only from Finance."""

    FACTS = ("kolovibe.finance.payment.succeeded.v1", "kolovibe.finance.payment.failed.v1")

    def setUp(self):
        self.finance_key, finance_public = keypair("finance-1")
        self.rogue_key, rogue_public = keypair("points-1")
        env = {"KOLOVIBE_ENV": "local", "KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(self.finance_key),
               "KOLOVIBE_EVENT_TRUST": json.dumps({"finance": {"finance-1": finance_public},
                                                   "points": {"points-1": rogue_public}})}
        patcher = patch.dict(os.environ, env, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        tree = ast.parse((ROOT / "services/events/service/domain_worker.py").read_text())
        self.rules = {self.FACTS[0]: frozenset({"finance"}), self.FACTS[1]: frozenset({"finance"})}
        table = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                     and getattr(node.targets[0], "id", None) == "PRODUCERS")
        # Issue 319 adds Finance's refund facts; the allow-list stays Finance-only.
        self.assertEqual(ast.unparse(table), '{SUCCEEDED: frozenset({\'finance\'}), FAILED: frozenset({\'finance\'}), '
                         'REFUND_SETTLED: frozenset({\'finance\'}), REFUND_FAILED: frozenset({\'finance\'})}')

    def test_the_publisher_signs_every_fact_for_events_through_domain_wire_args(self):
        text = (ROOT / "services/finance/service/fact_publisher.py").read_text()
        self.assertIn("args=domain_wire_args(body, audience=AUDIENCE)", text)
        self.assertIn('AUDIENCE = "events"', text)
        self.assertNotIn("wire_args(fact", text)  # never the legacy, possibly unsigned, form

    def test_the_events_worker_verifies_a_domain_fact_first(self):
        tree = ast.parse((ROOT / "services/events/service/domain_worker.py").read_text())
        task = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                    and node.name == "receive_event")
        self.assertEqual([a.arg for a in task.args.args], ["event_id", "event_type", "payload", "signature"])
        calls = [node for node in ast.walk(task) if isinstance(node, ast.Call) and hasattr(node.func, "id")]
        self.assertEqual(calls[0].func.id, "verify_domain")
        self.assertEqual(next(k.value.value for k in calls[0].keywords if k.arg == "audience"), "events")
        self.assertNotIn("verify", [call.func.id for call in calls])

    def test_a_finance_fact_verifies_and_anything_else_is_refused(self):
        payment = str(uuid.uuid4())
        envelope = signing.domain_envelope(uuid.uuid4(), self.FACTS[1], producer="finance", aggregate_id=payment,
                                           aggregate_version=2, data={"order_id": str(uuid.uuid4()),
                                                                      "payment_id": payment,
                                                                      "reason_code": "sandbox_declined"})
        args = signing.domain_wire_args(envelope, audience="events")
        self.assertEqual(signing.verify_domain(*args, audience="events", producers=self.rules), "finance")
        with self.assertRaises(signing.UnverifiedEvent):
            signing.verify_domain(*args[:3], None, audience="events", producers=self.rules)
        with self.assertRaises(signing.UnverifiedEvent):
            signing.verify_domain(*args, audience="identity", producers=self.rules)
        with patch.dict(os.environ, {"KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(self.rogue_key)}):
            forged = {**envelope, "producer": "points"}
            rogue = signing.domain_wire_args(forged, audience="events")
            claimed = rogue[:3] + [{**signing.sign(envelope["event_id"], self.FACTS[1], envelope, producer="points",
                                                   audience="events"), "producer": "finance"}]
        with self.assertRaises(signing.UnverifiedEvent):
            signing.verify_domain(*rogue, audience="events", producers=self.rules)
        with self.assertRaises(signing.UnverifiedEvent):
            signing.verify_domain(*[args[0], args[1], envelope, claimed[3]], audience="events", producers=self.rules)


if __name__ == "__main__":
    unittest.main()


class ProposedSecretsTests(unittest.TestCase):
    def test_the_proposed_trust_table_matches_the_catalogue_routes(self):
        import yaml

        spec = importlib.util.spec_from_file_location("generate_r1_secrets", ROOT / "scripts/ops/generate_r1_secrets.py")
        source = (ROOT / "scripts/ops/generate_r1_secrets.py").read_text()
        self.assertIn("PROPOSED_EVENT_TRUST", source)
        tree = ast.parse(source)
        table = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                     and getattr(node.targets[0], "id", None) == "PROPOSED_EVENT_TRUST")
        trust = ast.literal_eval(table)
        catalogue = yaml.safe_load((ROOT / "packages/contracts/events/catalogue.yaml").read_text())
        expected = {}
        for event in catalogue["events"]:
            privacy_route = event["event_type"].endswith((
                "privacy.erasure_requested.v1", "privacy.export_requested.v1",
                "privacy.erasure_confirmed.v1", "privacy.export_delivered.v1",
            ))
            if event["envelope"] == "legacy" or privacy_route:
                expected.setdefault(event["consumer"], set()).add(event["producer"])
        expected.setdefault("events", set()).add("finance")
        expected.setdefault("engagement", set()).add("engagement")  # its own outbox loop
        expected.setdefault("points", set()).add("points")
        self.assertEqual({k: set(v) for k, v in trust.items()}, expected)
        self.assertIsNotNone(spec)

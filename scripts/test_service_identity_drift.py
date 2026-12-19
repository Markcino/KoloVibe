"""Keep the service-identity code identical and the caller policy least-privilege."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("gateway", "identity", "creators", "content", "engagement", "points", "moderation", "audit", "business",
            "events", "advertising", "finance")
PRODUCERS = {"identity", "moderation", "creators", "content", "points", "business", "events", "advertising"}


def shared(path, kind):
    text = path.read_text()
    match = re.search(rf"^# BEGIN shared service-identity {kind}.*?^# END shared service-identity {kind}\n",
                      text, re.S | re.M)
    assert match, f"{path} lacks the shared {kind} block"
    return match.group(0)


def policy(service):
    tree = ast.parse((ROOT / "services" / service / "service" / "service_auth.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "CALLER_PATHS":
            return ast.literal_eval(node.value)
    raise AssertionError(f"{service} has no CALLER_PATHS")


class ServiceIdentityDriftTests(unittest.TestCase):
    def test_verifier_signer_and_tests_are_identical_in_every_service(self):
        for label, name, kind in (("verifier", "service/service_auth.py", "verifier"),
                                  ("signer", "service/internal_client.py", "signer")):
            blocks = {service: shared(ROOT / "services" / service / name, kind) for service in SERVICES}
            self.assertEqual(len(set(blocks.values())), 1, f"{label} code drifted between services")
        for name in ("test_service_identity.py", "test_signing_keys.py"):
            copies = {service: (ROOT / "services" / service / "tests" / name).read_text() for service in SERVICES}
            self.assertEqual(len(set(copies.values())), 1, f"{name} drifted between services")

    def test_each_service_accepts_only_least_privilege_callers(self):
        policies = {service: policy(service) for service in SERVICES}
        self.assertEqual(policies["gateway"], {})
        for service in ("points", "moderation"):
            self.assertEqual(set(policies[service]), {"gateway"}, service)
        self.assertEqual(policies["identity"], {"gateway": ("/internal/",),
                                                "content": ("/internal/auth/image-session",
                                                            "/internal/avatar/authority"),
                                                # D-10: Moderation reviews profile photos through one door only.
                                                "moderation": ("/internal/moderation/profile-photos",),
                                                # DEC-P2-27 O5: Advertising reads one advertising purpose consent.
                                                "advertising": ("/internal/consents/advertising",)})
        # FP-NT: Engagement and Content read one creator's account for their notification-context answers.
        self.assertEqual(set(policies["creators"]), {"gateway", "engagement", "content"})
        for caller in ("engagement", "content"):
            self.assertEqual(policies["creators"][caller], ("/internal/creators/notification-recipient",))
        # FP-CM: Moderation reads one comment's restricted context; FP-NT: Identity reads notification recipients.
        self.assertEqual(set(policies["engagement"]), {"gateway", "moderation", "identity", "finance"})
        self.assertEqual(policies["engagement"]["finance"], ("/internal/engagement/views-snapshots/",))
        self.assertEqual(policies["engagement"]["moderation"], ("/internal/moderation/comments/",))
        self.assertEqual(policies["engagement"]["identity"], ("/internal/engagement/notification-context/",))
        self.assertEqual(set(policies["content"]), {"gateway", "moderation", "identity"})
        self.assertEqual(policies["content"]["moderation"], ("/internal/videos/moderation/",))
        # D-10: Identity, as the avatar_profile owner, asks only whether one ready image may be attached.
        # It also signs one short-lived preview of a pending photo for the moderator review.
        self.assertEqual(policies["content"]["identity"], ("/internal/image-attachments", "/internal/image-reads"))
        self.assertEqual(policies["business"], {"gateway": ("/internal/probe", "/internal/business/")})
        # E5b (DEC-P2-24): Finance reads an order's frozen pricing snapshot, and Events asks Finance for a payment.
        # Issue 319: Events asks Finance for a refund, and Finance reads that refund request back first.
        self.assertEqual(policies["events"], {"gateway": ("/internal/probe", "/internal/events/"),
                                              "finance": ("/internal/events/order-pricing/",
                                                          "/internal/events/refund-requests/")})
        self.assertEqual(policies["advertising"], {"gateway": ("/internal/probe", "/internal/advertising/")})
        # Issues 314 and 317: the Gateway reaches exactly the Finance staff operations, never a prefix.
        self.assertEqual(policies["finance"], {"gateway": ("/internal/probe", *(
                                                   f"/internal/finance/staff_{name}" for name in (
                                                       "grant_list", "grant_change_list", "grant_change_request",
                                                       "grant_change_decide", "period_list", "period_close_request",
                                                       "period_close_approve"))),
                                               "events": ("/internal/finance/payment-intents",
                                                          "/internal/finance/refund-requests"),
                                               "identity": ("/internal/finance/notification-context/",)})
        self.assertEqual(set(policies["audit"]), PRODUCERS | {"gateway"})
        self.assertEqual(policies["audit"]["gateway"], ("/internal/probe", "/internal/audit/read"))
        # Mandate 3.4: Identity alone may also read the erasure recovery source after a restore.
        self.assertEqual(policies["audit"]["identity"], ("/internal/security-events", "/internal/audit/erasure-recovery"))
        for producer in PRODUCERS - {"identity"}:
            self.assertEqual(policies["audit"][producer], ("/internal/security-events",))

    def test_no_service_names_itself_as_a_caller(self):
        for service in SERVICES:
            self.assertNotIn(service, policy(service))


if __name__ == "__main__":
    unittest.main()

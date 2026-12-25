"""Decision C erasure and export on REAL RabbitMQ over TLS across all nine service-owned data participants.

Identity records one request per participant in its outbox and publishes signed legacy or domain-v1 messages through
the proposed broker accounts. Each worker mutates only its own data and records a signed reply in the same transaction.
Identity confirms every job before completion. Creators releases the Moderation/Content requests; Content uses its real
media worker with only R2 replaced by a file-backed stand-in. The proposed grants are proven least-privilege.

It runs on disposable infrastructure only and changes nothing on staging. Needs PostgreSQL and RabbitMQ binaries, an
unprivileged user and a free loopback port 5671. Run from the repository root:
    python scripts/verify_erasure_pipeline_broker.py
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "ops"), str(HERE.parent / "services")]

import generate_r1_secrets as gen  # noqa: E402
from test_postgres_foundations import postgres_fixture  # noqa: E402
from verify_event_pipeline_broker import Broker, VHOST, eventually, keypair  # noqa: E402

import render_production_stack as renderer  # noqa: E402

STEPS = HERE / "erasure_pipeline_steps.py"
SIGNING_VARIABLES = ("KOLOVIBE_EVENT_PUBLISH_MODE", "KOLOVIBE_LEGACY_EVENT_TYPES")


def production_signing(service):
    """{variable: value} of the signing settings every broker process of `service` carries in the production stack."""
    import yaml

    found = set()
    for definition in yaml.safe_load(renderer.PRODUCTION.read_text())["services"].values():
        environment = definition.get("environment") or {}
        broker = "rabbitmq_url" in {m["target"] for m in definition.get("secrets", ())}
        if broker and environment.get("KOLOVIBE_SERVICE_NAME") == service:
            found.add(tuple((name, environment[name]) for name in SIGNING_VARIABLES if name in environment))
    if len(found) != 1:
        raise RuntimeError(f"{service}: the production broker processes must carry one signing configuration")
    return dict(found.pop())
IDENTITY, ENGAGEMENT, POINTS = "kolovibe.identity", "kolovibe.engagement", "kolovibe.points"
CREATORS, MODERATION, CONTENT = "kolovibe.creators", "kolovibe.moderation", "kolovibe.content.media"
BUSINESS = "kolovibe.business"
FINANCE, EVENTS, ADVERTISING = "kolovibe.finance", "kolovibe.events", "kolovibe.advertising"
PARTICIPANTS = {"engagement": ENGAGEMENT, "creators": CREATORS, "moderation": MODERATION, "content": CONTENT,
                "business": BUSINESS, "finance": FINANCE, "events": EVENTS, "advertising": ADVERTISING,
                "points": POINTS}
ACCOUNTS = {**gen.BROKER_ACCOUNTS, **gen.PROPOSED_BROKER_ACCOUNTS,
            **gen.PROPOSED_FINANCE_EVENTS_BROKER_ACCOUNTS}
PERMISSIONS = {**gen.BROKER_PERMISSIONS, **gen.PROPOSED_BROKER_PERMISSIONS,
               **gen.PROPOSED_FINANCE_EVENTS_BROKER_PERMISSIONS}


class ErasureBroker(Broker):
    """The shared disposable broker, provisioned with the proposed Decision C grants and Identity's queue."""

    def __init__(self, base):
        super().__init__(base)
        self.passwords.update({
            name: "p" + uuid.uuid4().hex
            for name in set(gen.PROPOSED_BROKER_ACCOUNTS) | set(gen.PROPOSED_FINANCE_EVENTS_BROKER_ACCOUNTS)
        })

    def user(self, service):
        return "kv_admin" if service == "admin" else ACCOUNTS[service]

    def provision(self):
        self.ctl("add_vhost", VHOST)
        self.ctl("add_user", "kv_admin", self.passwords["admin"])
        self.ctl("set_permissions", "-p", VHOST, "kv_admin", ".*", ".*", ".*")
        for service, user in ACCOUNTS.items():
            self.ctl("add_user", user, self.passwords[service])
            self.ctl("set_permissions", "-p", VHOST, user, *PERMISSIONS[service])
        from kombu import Exchange, Queue

        with self.connection("admin") as connection:
            for name in (IDENTITY, *PARTICIPANTS.values()):
                Queue(name, exchange=Exchange(name, type="direct", durable=True), routing_key=name,
                      durable=True)(connection.default_channel).declare()


class ErasurePipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack, cls.workers = [], {}
        try:
            cls.postgres = postgres_fixture()
            _, cls.environments = cls.postgres.__enter__()
            cls.stack.append(lambda: cls.postgres.__exit__(None, None, None))
            cls.directory = tempfile.mkdtemp(prefix="kolovibe-erasure-")
            cls.stack.append(lambda: shutil.rmtree(cls.directory, ignore_errors=True))
            cls.broker = ErasureBroker(cls.directory)
            cls.stack.append(cls.broker.stop)
            cls.broker.start()
            cls.env = {service: dict(cls.environments[service], KOLOVIBE_ENV="local", SSL_CERT_FILE=str(cls.broker.ca),
                                     KOLOVIBE_RABBITMQ_URL=cls.broker.url(service),
                                     KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS="5",
                                     KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS="10",
                                     KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS="10",
                                     KOLOVIBE_DEAD_LETTER_MODE="publish")
                       for service in ("identity", *PARTICIPANTS)}
            cls.bucket = str(Path(cls.directory) / "deleted-objects.txt")  # Content's stand-in for private R2
            cls.env["content"]["KOLOVIBE_LOCAL_MEDIA_ENABLED"] = "1"
            cls.env["identity"]["KOLOVIBE_EXPORT_RETRIEVAL_SECONDS"] = "3600"  # a test value; the real one is the owner's
            # E-09a/b regression: the signing configuration is the production stack's own, not chosen here. Each
            # process gets its service's publish mode (and any unsigned-acceptance list) from the committed
            # infra/production/stack/production.yml, and the trust file the secrets bootstrap would write
            # (render_production_stack.event_trust). Only the keys are disposable.
            keys = {service: keypair(f"{service}-erasure-test") for service in ("identity", *PARTICIPANTS)}
            trust = renderer.event_trust()
            # The harness runs Events' full local worker, which refuses to start without Finance's payment-fact key
            # (production runs only its erasure-only worker, which trusts Identity alone). This widens nothing on
            # the Identity route under test.
            trust["events"] = sorted(set(trust["events"]) | {"finance"})
            for service, (private, _) in keys.items():
                cls.env[service].update(production_signing(service), KOLOVIBE_EVENT_SIGNING_KEY=json.dumps(private),
                                        KOLOVIBE_EVENT_TRUST=json.dumps({name: {keys[name][0]["key_id"]: keys[name][1]}
                                                                         for name in trust[service] if name in keys}))
            for service, queue in (*PARTICIPANTS.items(), ("identity", IDENTITY)):
                log = open(Path(cls.directory) / f"{service}-worker.log", "wb")
                worker = subprocess.Popen([sys.executable, str(STEPS), service, "worker",
                                           json.dumps({"bucket": cls.bucket})], env=cls.env[service],
                                          stdout=log, stderr=subprocess.STDOUT)
                cls.workers[service] = (worker, log)
                cls.stack.append(lambda w=worker, f=log: (w.terminate(), w.wait(timeout=30), f.close()))
                eventually(lambda q=queue, w=worker: cls.broker.consumers(q) >= 1 or w.poll() is not None, 60,
                           f"The {service} worker never registered a consumer")
                if worker.poll() is not None:
                    raise RuntimeError(f"{service} worker exited: "
                                       + Path(cls.directory, f"{service}-worker.log").read_text()[-800:])
        except BaseException:
            cls.tearDownClass()
            raise

    @classmethod
    def tearDownClass(cls):
        while cls.stack:
            try:
                cls.stack.pop()()
            except Exception as error:
                print("teardown:", type(error).__name__, file=sys.stderr)

    def tearDown(self):
        if not self._outcome.success:  # the disposable directory is removed with the class, so show why now
            for service in self.workers:
                text = (Path(self.directory) / f"{service}-worker.log").read_text(errors="replace")
                print(f"--- {service} worker log (tail) ---\n{text[-2000:]}", file=sys.stderr)

    def step(self, service, name, **arguments):
        result = subprocess.run([sys.executable, str(STEPS), service, name, json.dumps(arguments)], env=self.env[service],
                                capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])
        line = next(line for line in result.stdout.splitlines() if line.startswith("RESULT "))
        return json.loads(line[len("RESULT "):])

    def attempt(self, service, action):
        try:
            with self.broker.connection(service) as connection:
                action(connection)
            return "allowed"
        except Exception as error:
            return type(error).__name__

    def test_1_an_approved_deletion_is_erased_and_confirmed_across_the_real_broker(self):
        approved = self.step("identity", "approve")
        person, other = approved["account_id"], str(uuid.uuid4())
        for service in ("engagement", "creators", "moderation", "business",
                        "finance", "events", "advertising", "points"):
            self.step(service, "seed", account_id=person, other_id=other)
        profile = self.step("creators", "profile", account_id=person)["creator_id"]
        self.step("content", "seed", account_id=person, other_id=other, creator_id=profile)
        self.assertEqual(
            self.step("identity", "dispatch_role"), {"sent": 7, "errors": []},
            "Finance, Events, Advertising and Points join the first batch; Moderation and Content wait for Creators",
        )

        def erased(service, done):
            state = self.step(service, "state", account_id=person, other_id=other, bucket=self.bucket)
            return state if done(state) else None

        def jobs():
            return self.step("identity", "state", request_id=approved["request_id"])["jobs"]

        engagement = eventually(lambda: erased("engagement", lambda s: s["person"]["VideoLike"] == 0), 60,
                                "Engagement never erased the account")
        self.assertEqual(engagement["person"], {"VideoLike": 0, "CreatorFollow": 0, "VideoShare": 0,
                                                "WatchSession": 0, "QualifiedWatch": 1})
        self.assertEqual(engagement["other"], {"VideoLike": 1, "CreatorFollow": 1, "VideoShare": 1,
                                               "WatchSession": 1, "QualifiedWatch": 0}, "another account is untouched")
        creators = eventually(lambda: erased("creators", lambda s: s["confirmations_pending"] == 1), 60,
                              "Creators never erased the account")
        self.assertEqual(creators["person"], {"profiles": 0, "applications": 0, "onboarding_events": 0})
        self.assertEqual(creators["other"], {"profiles": 1, "applications": 1, "onboarding_events": 1})
        self.assertEqual(self.step("creators", "dispatch_role"), {"sent": 1, "errors": []})
        eventually(lambda: jobs()["creators"]["confirmed"] or None, 60, "Identity never confirmed Creators")
        self.assertEqual(self.step("identity", "dispatch_role"), {"sent": 2, "errors": []},
                         "the Creators confirmation released the Moderation and Content requests")
        moderation = eventually(lambda: erased("moderation", lambda s: s["confirmations_pending"] == 1), 60,
                                "Moderation never erased the account")
        self.assertEqual((moderation["person"], moderation["other"], moderation["details_left"]),
                         ({"reports": 0}, {"reports": 1}, 1), "only the other account's report keeps its text")
        content = eventually(lambda: erased("content", lambda s: s["confirmations_pending"] == 1), 60,
                             "Content never erased the creator's videos")
        self.assertEqual((content["titled"], content["removed"]), (1, 1), "only the creator's own video is emptied")
        self.assertEqual(len(content["deleted_keys"]), 2, "its rendition and its original were removed from storage")
        business = eventually(lambda: erased("business", lambda s: s["confirmations_pending"] == 1), 60,
                              "Business never erased the account")
        self.assertEqual((business["person"], business["other"]),
                         ({"active_staff": 0, "grants": 0}, {"active_staff": 1, "grants": 1}))
        finance = eventually(lambda: erased("finance", lambda s: s["confirmations_pending"] == 1), 60,
                             "Finance never recorded its retained outcome")
        events = eventually(lambda: erased("events", lambda s: s["confirmations_pending"] == 1), 60,
                            "Events never recorded its retained outcome")
        advertising = eventually(lambda: erased("advertising", lambda s: s["confirmations_pending"] == 1), 60,
                                 "Advertising never recorded its retained outcome")
        points = eventually(lambda: erased("points", lambda s: s["confirmations_pending"] == 1), 60,
                            "Points never recorded its retained outcome")
        self.assertEqual(finance["person"], {"payments": 1})
        self.assertEqual(finance["other"], {"payments": 1}, "Finance evidence is append-only for both accounts")
        self.assertEqual(events["person"], {"organizers": 1, "active_memberships": 1})
        self.assertEqual(events["other"], {"organizers": 1, "active_memberships": 2})
        self.assertEqual(advertising["person"], {"advertisers": 1, "active_memberships": 1})
        self.assertEqual(advertising["other"], {"advertisers": 1, "active_memberships": 2})
        self.assertEqual(points["person"], {"entries": 1, "receipts": 1, "daily_counts": 1})
        self.assertEqual(points["other"], {"entries": 1, "receipts": 1, "daily_counts": 1})
        for service in ("engagement", "moderation", "content", "business",
                        "finance", "events", "advertising", "points"):
            self.assertEqual(self.step(service, "dispatch_role"), {"sent": 1, "errors": []}, service)

        def confirmed():
            state = self.step("identity", "state", request_id=approved["request_id"])
            return state if all(job["confirmed"] for job in state["jobs"].values()) else None

        result = eventually(confirmed, 60, "Identity never confirmed every job")
        jobs = result["jobs"]
        self.assertEqual(set(jobs), set(PARTICIPANTS))
        # The harness seeds no comments (FP-CM, aa0cd0fa), so Engagement reports those categories as zero.
        self.assertEqual(jobs["engagement"]["counts"], {"likes": 1, "follows": 1, "shares": 1, "watch_sessions": 1,
                                                        "comments": 0, "comment_blocks": 0})
        self.assertEqual(jobs["engagement"]["retained"], ["qualified_watches"])
        self.assertEqual(jobs["creators"]["counts"], {"application": 1, "profile": 1, "profile_deidentified": 0,
                                                      "copyright_review_grant": 0,
                                                      "onboarding_events_deidentified": 1})
        self.assertEqual((jobs["creators"]["retained"], jobs["moderation"]["retained"]), ([], []))
        self.assertEqual(jobs["moderation"]["counts"]["reports_deidentified"], 1)
        self.assertEqual(result["status"], "processing", "a retained category keeps the request open")
        self.assertEqual(jobs["content"]["counts"], {"media_objects": 2, "metadata_revisions": 0, "upload_records": 1,
                                                     "videos_emptied": 1})
        self.assertEqual(jobs["content"]["retained"], ["attestations"])
        self.assertEqual(jobs["business"]["counts"], {"registration_grant": 1, "staff_memberships_revoked": 1,
                                                      "invitations_revoked": 0, "reviewer_grants_deactivated": 0})
        self.assertEqual(jobs["business"]["retained"], [])
        self.assertEqual(jobs["finance"]["retained"], ["payment_ledger_evidence"])
        self.assertIn("owner_memberships", jobs["events"]["retained"])
        self.assertIn("owner_memberships", jobs["advertising"]["retained"])
        self.assertEqual(set(jobs["points"]["retained"]),
                         {"points_ledger", "qualification_receipts", "daily_counts"})
        self.assertEqual(result["audit"], 9)
        for queue in (*PARTICIPANTS.values(), IDENTITY):
            eventually(lambda q=queue: self.broker.queue_state(q) == (0, 0), 30, f"{queue} did not drain")

    def test_3_an_access_export_is_assembled_by_every_service_across_the_real_broker(self):
        approved = self.step("identity", "approve_access")
        person, other = approved["account_id"], str(uuid.uuid4())
        for service in ("engagement", "creators", "finance", "events", "advertising", "points"):
            self.step(service, "seed", account_id=person, other_id=other)

        def assembled(service):
            eventually(lambda: self.step(service, "export_pending")["pending"] == 1 or None, 60,
                       f"{service} never assembled its part")
            self.assertEqual(self.step(service, "dispatch_role"), {"sent": 1, "errors": []}, service)

        def state():
            return self.step("identity", "export_state", request_id=approved["request_id"])

        self.assertEqual(
            self.step("identity", "dispatch_role"), {"sent": 7, "errors": []},
            "all direct participants except Moderation and Content answer the first batch",
        )
        for service in ("engagement", "creators", "business",
                        "finance", "events", "advertising", "points"):
            assembled(service)
        eventually(lambda: state()["parts"]["creators"]["delivered"] or None, 60, "Identity never stored Creators")
        early = state()
        self.assertEqual((early["status"], early["retrieval"]), ("processing", [409, "export_not_ready"]),
                         "never retrievable while a service has not delivered")
        self.assertEqual(self.step("identity", "dispatch_role"), {"sent": 2, "errors": []},
                         "the Creators part released the Moderation and Content requests")
        for service in ("moderation", "content"):
            assembled(service)
        result = eventually(lambda: (lambda s: s if s["status"] == "completed" else None)(state()), 60,
                            "the export never became ready")
        self.assertEqual(result["waiting_on"], [])
        self.assertEqual(result["parts"]["engagement"]["counts"], {"likes": 1, "follows": 1, "shares": 1,
                                                                   "watch_sessions": 1, "qualified_watches": 1,
                                                                   "comments": 0})
        self.assertEqual(result["parts"]["creators"]["counts"]["profile"], 1)
        self.assertEqual(result["retrieval"], [200, sorted({"business", "content", "creators", "engagement", "identity",
                                                            "moderation", "finance", "events", "advertising",
                                                            "points"})])
        self.assertEqual(result["other_account"], 404)
        for queue in (*PARTICIPANTS.values(), IDENTITY):
            eventually(lambda q=queue: self.broker.queue_state(q) == (0, 0), 30, f"{queue} did not drain")

    def test_2_the_proposed_grants_are_least_privilege(self):
        from kombu import Exchange, Producer

        def publish(exchange):
            return lambda c: Producer(c.default_channel).publish(
                {"probe": True}, exchange=Exchange(exchange, type="direct", no_declare=True), routing_key=exchange,
                declare=[], retry=False, mandatory=False)

        for service, queue in PARTICIPANTS.items():
            self.assertEqual(self.attempt("identity", publish(queue)), "allowed", service)
            self.assertEqual(self.attempt(service, publish(IDENTITY)), "allowed", service)
        refused = {
            "identity consumes the engagement queue": self.attempt("identity", lambda c: c.default_channel.basic_get(ENGAGEMENT)),
            "identity declares a queue": self.attempt("identity", lambda c: c.default_channel.queue_declare("rogue.q")),
            "engagement consumes the identity queue": self.attempt("engagement", lambda c: c.default_channel.basic_get(IDENTITY)),
            "creators publishes to moderation": self.attempt("creators", publish(MODERATION)),
            "creators consumes the identity queue": self.attempt("creators", lambda c: c.default_channel.basic_get(IDENTITY)),
            "moderation publishes to engagement": self.attempt("moderation", publish(ENGAGEMENT)),
            "moderation declares a queue": self.attempt("moderation", lambda c: c.default_channel.queue_declare("rogue.q")),
            "content publishes to creators": self.attempt("content", publish(CREATORS)),
            "business publishes to engagement": self.attempt("business", publish(ENGAGEMENT)),
            "business consumes the identity queue": self.attempt("business", lambda c: c.default_channel.basic_get(IDENTITY)),
            "content consumes the identity queue": self.attempt("content", lambda c: c.default_channel.basic_get(IDENTITY)),
            "identity consumes the creators queue": self.attempt("identity", lambda c: c.default_channel.basic_get(CREATORS)),
            "points consumes the identity queue": self.attempt("points", lambda c: c.default_channel.basic_get(IDENTITY)),
            "finance consumes the identity queue": self.attempt("finance", lambda c: c.default_channel.basic_get(IDENTITY)),
            "events publishes to finance": self.attempt("events", publish(FINANCE)),
            "advertising publishes to events": self.attempt("advertising", publish(EVENTS)),
        }
        self.assertEqual(set(refused.values()), {"AccessRefused"}, refused)
        # Drain the two probes so the queues are clean for anything that follows.
        with self.broker.connection("admin") as connection:
            for queue in (*PARTICIPANTS.values(), IDENTITY):
                connection.default_channel.queue_purge(queue)


if __name__ == "__main__":
    unittest.main(verbosity=2)

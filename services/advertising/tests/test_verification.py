"""""Advertiser verification: submission, reviewer queue, claim and decision (AD-R-003; DR-AD-12 fail closed)."""
from uuid import uuid4

from django.test import override_settings

from service.models import AuditEvent, AdvertisingGrant, Advertiser, VerificationDecision

from .support import POLICY, AdvertisingTestCase

EVIDENCE = [{"kind": "contact_channel", "reference": "+231 555 0100 confirmed by call-back"},
            {"kind": "declaration", "reference": "I organise community concerts in Monrovia."}]


class VerificationTestCase(AdvertisingTestCase):
    def setUp(self):
        super().setUp()
        self.owner, advertiser = self.register()
        self.org = advertiser["id"]
        self.reviewer = uuid4()
        self.review_grant(self.reviewer)

    def review_grant(self, account, scope=None):
        AdvertisingGrant.objects.create(account_id=account, grant="advertiser_review", scope_id=scope,
                                   reason_code="reviewer_rota", requested_by_account_id=uuid4(),
                                   approved_by_account_id=uuid4())

    def staff(self, operation, data, actor=None, role="moderator", **kwargs):
        return self.call(operation, data, actor=actor or self.reviewer, role=role, mfa=True, **kwargs)

    def submit(self, **extra):
        status, body = self.call("verification_submit", {"advertiser_id": self.org, "evidence": EVIDENCE, **extra},
                                 actor=self.owner)
        self.assertEqual(status, 202, body)
        return body

    def claim(self, case, actor=None):
        status, body = self.staff("review_claim", {"case_id": case["id"], "version": case["version"]}, actor)
        self.assertEqual(status, 202, body)
        return body

    def decide(self, case, outcome, actor=None, **extra):
        data = {"case_id": case["id"], "outcome": outcome, "reason_code": "evidence_sufficient",
                "policy_version": "ad_verification_v1", "version": case["version"], **extra}
        return self.staff("review_decide", data, actor)


class SubmissionTests(VerificationTestCase):
    def test_owner_submits_and_the_team_sees_only_the_projection(self):
        self.assertEqual(self.call("verification_get", {"advertiser_id": self.org}, actor=self.owner)[1]["code"],
                         "verification_not_found")
        case = self.submit()
        self.assertEqual((case["state"], case["organization_id"], case["reason_code"]), ("submitted", self.org, None))
        manager, _ = self.add_member(self.owner, self.org, "manager")
        status, body = self.call("verification_get", {"advertiser_id": self.org}, actor=manager)
        self.assertEqual((status, set(body)), (200, {"id", "organization_id", "state", "version", "submitted_at",
                                                     "reason_code"}))
        advertiser = Advertiser.objects.get(pk=self.org)
        self.assertEqual((advertiser.state, advertiser.verification_state), ("pending_verification", "submitted"))
        self.assertTrue(AuditEvent.objects.filter(kind="advertising.verification_submitted").exists())

    def test_only_the_owner_submits(self):
        manager, _ = self.add_member(self.owner, self.org, "manager")
        status, body = self.call("verification_submit", {"advertiser_id": self.org, "evidence": EVIDENCE}, actor=manager)
        self.assertEqual((status, body["code"]), (404, "not_found"))

    def test_evidence_is_bounded_and_its_kinds_come_from_policy(self):
        for evidence in ([], [{"kind": "contact_channel"}], [{"kind": "Bad", "reference": "x"}],
                         [{"kind": "declaration", "reference": "x" * 1001}], EVIDENCE * 11,
                         [{"kind": "declaration", "reference": "x", "file": "id.png"}]):
            with self.subTest(evidence=evidence):
                status, body = self.call("verification_submit", {"advertiser_id": self.org, "evidence": evidence},
                                         actor=self.owner)
                self.assertEqual(status, 400, body)
        status, body = self.call("verification_submit", {"advertiser_id": self.org,
                                                         "evidence": [{"kind": "passport_scan", "reference": "x"}]},
                                 actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "evidence_kind_not_accepted"))

    def test_missing_policy_fails_closed(self):
        for name in ("verification_evidence_kinds", "max_verification_submissions"):
            with self.subTest(missing=name), override_settings(ADVERTISING_POLICY={k: v for k, v in POLICY.items()
                                                                              if k != name}):
                status, body = self.call("verification_submit", {"advertiser_id": self.org, "evidence": EVIDENCE},
                                         actor=self.owner)
                self.assertEqual((status, body["code"]), (503, "policy_unavailable"))
        with override_settings(ADVERTISING_POLICY={**POLICY, "verification_evidence_kinds": ["ok", "Not A Code"]}):
            status, body = self.call("verification_submit", {"advertiser_id": self.org, "evidence": EVIDENCE},
                                     actor=self.owner)
            self.assertEqual((status, body["code"]), (503, "policy_unavailable"))

    def test_one_open_case_and_resubmission_is_versioned_and_limited(self):
        case = self.submit()
        status, body = self.call("verification_submit", {"advertiser_id": self.org, "evidence": EVIDENCE},
                                 actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "verification_open"))
        claimed = self.claim(case)
        status, rejected = self.decide(claimed, "reject", reason_code="evidence_insufficient")
        self.assertEqual((status, rejected["state"]), (202, "rejected"))
        status, body = self.call("verification_submit", {"advertiser_id": self.org, "evidence": EVIDENCE},
                                 actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "stale_version"))
        second = self.submit(version=rejected["version"])
        self.decide(self.claim(second), "reject", reason_code="evidence_insufficient")
        latest = self.call("verification_get", {"advertiser_id": self.org}, actor=self.owner)[1]
        status, body = self.call("verification_submit", {"advertiser_id": self.org, "evidence": EVIDENCE,
                                                         "version": latest["version"]}, actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "submission_limit"))

    def test_respond_answers_a_request_for_information_only(self):
        status, body = self.call("verification_respond", {"advertiser_id": self.org, "evidence": EVIDENCE,
                                                          "version": 1}, actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "no_open_request"))
        case = self.submit()
        status, asked = self.decide(self.claim(case), "changes_requested", reason_code="contact_unconfirmed")
        self.assertEqual((status, asked["state"], asked["reason_code"]),
                         (202, "information_requested", "contact_unconfirmed"))
        data = {"advertiser_id": self.org, "evidence": EVIDENCE[:1], "version": asked["version"]}
        status, answered = self.call("verification_respond", data, actor=self.owner)
        self.assertEqual((status, answered["state"]), (202, "submitted"))
        status, detail = self.staff("review_case", {"case_id": case["id"]})
        self.assertEqual((len(detail["evidence"]), detail["claimed_by"]), (3, None))

    def test_a_suspended_advertiser_cannot_submit(self):
        Advertiser.objects.filter(pk=self.org).update(state="suspended")
        status, body = self.call("verification_submit", {"advertiser_id": self.org, "evidence": EVIDENCE},
                                 actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "advertiser_suspended"))


class ReviewTests(VerificationTestCase):
    def test_approval_verifies_the_advertiser_and_records_the_decision(self):
        case = self.submit()
        claimed = self.claim(case)
        self.assertEqual((claimed["state"], claimed["claimed_by"]), ("claimed", str(self.reviewer)))
        status, decided = self.decide(claimed, "approve")
        self.assertEqual((status, decided["state"], decided["reason_code"]), (202, "approved", "evidence_sufficient"))
        advertiser = Advertiser.objects.get(pk=self.org)
        self.assertEqual((advertiser.state, advertiser.verification_state), ("verified", "approved"))
        decision = VerificationDecision.objects.get()
        self.assertEqual((decision.decided_by_account_id, decision.policy_version),
                         (self.reviewer, "ad_verification_v1"))
        status, body = self.call("verification_submit", {"advertiser_id": self.org, "evidence": EVIDENCE,
                                                         "version": decided["version"]}, actor=self.owner)
        self.assertEqual((status, body["code"]), (409, "already_verified"))

    def test_a_decision_needs_my_claim_the_current_version_and_policy(self):
        case = self.submit()
        self.assertEqual(self.decide(case, "approve")[1]["code"], "claim_required")
        claimed = self.claim(case)
        other = uuid4()
        self.review_grant(other)
        self.assertEqual(self.decide(claimed, "approve", actor=other)[1]["code"], "claim_required")
        self.assertEqual(self.decide(claimed, "approve", version=1)[1]["code"], "stale_version")
        self.assertEqual(self.decide(claimed, "approve", policy_version="ad_verification_v0")[1]["code"],
                         "policy_version_mismatch")
        self.assertEqual(self.decide(claimed, "approve", reason_code="made_up")[0], 400)
        for outcome in ("remove", "hold", "Approve"):
            self.assertEqual(self.decide(claimed, outcome)[0], 400, outcome)
        with override_settings(ADVERTISING_POLICY={k: v for k, v in POLICY.items() if k != "verification_policy_version"}):
            self.assertEqual(self.decide(claimed, "approve")[1]["code"], "policy_unavailable")
        self.assertEqual(self.claim_conflict(claimed), (409, "state_conflict"))

    def claim_conflict(self, case):
        status, body = self.staff("review_claim", {"case_id": case["id"], "version": case["version"]})
        return status, body["code"]

    def test_reviewers_need_a_covering_grant_and_never_review_their_own_advertiser(self):
        case = self.submit()
        outsider = uuid4()
        self.assertEqual(self.staff("review_queue", {}, outsider)[1]["code"], "review_grant_required")
        self.assertEqual(self.staff("review_case", {"case_id": case["id"]}, outsider)[0], 404)
        scoped_elsewhere = uuid4()
        self.review_grant(scoped_elsewhere, scope=uuid4())
        self.assertEqual(self.staff("review_queue", {}, scoped_elsewhere)[1]["items"], [])
        self.assertEqual(self.staff("review_case", {"case_id": case["id"]}, scoped_elsewhere)[0], 404)
        scoped_here = uuid4()
        self.review_grant(scoped_here, scope=self.org)
        self.assertEqual([c["id"] for c in self.staff("review_queue", {}, scoped_here)[1]["items"]], [case["id"]])
        # A former member keeps no review authority over the advertiser, with or without a grant.
        former, _ = self.add_member(self.owner, self.org, "analyst")
        AdvertisingGrant.objects.create(account_id=former, grant="advertiser_review", reason_code="x",
                                   requested_by_account_id=uuid4(), approved_by_account_id=uuid4())
        self.assertEqual(self.staff("review_queue", {}, former)[1]["items"], [])
        self.assertEqual(self.staff("review_claim", {"case_id": case["id"], "version": 1}, former)[0], 404)
        AdvertisingGrant.objects.filter(account_id=self.reviewer).update(state="revoked")
        self.assertEqual(self.staff("review_case", {"case_id": case["id"]})[0], 404)

    def test_queue_hides_evidence_filters_by_assignment_and_is_audited(self):
        case = self.submit()
        status, queue = self.staff("review_queue", {})
        self.assertEqual((status, [c["id"] for c in queue["items"]], queue["items"][0]["evidence"]),
                         (200, [case["id"]], []))
        self.assertEqual(len(self.staff("review_queue", {"assignment": "me"})[1]["items"]), 0)
        self.claim(case)
        self.assertEqual(len(self.staff("review_queue", {"assignment": "me"})[1]["items"]), 1)
        self.assertEqual(len(self.staff("review_queue", {"assignment": "unclaimed"})[1]["items"]), 0)
        self.assertEqual(self.staff("review_case", {"case_id": case["id"], "assignment": "unclaimed"})[0], 404)
        self.assertEqual(self.staff("review_queue", {"assignment": "everyone"})[0], 400)
        self.assertTrue(AuditEvent.objects.filter(kind="advertising.verification_queue_read").exists())
        self.assertTrue(AuditEvent.objects.filter(kind="advertising.verification_claimed").exists())

    def test_reviewers_need_mfa_and_a_verified_email(self):
        case = self.submit()
        self.assertEqual(self.call("review_case", {"case_id": case["id"]}, actor=self.reviewer, role="moderator",
                                   mfa=False)[0], 403)
        status, body = self.staff("review_case", {"case_id": case["id"]}, verified=False)
        self.assertEqual((status, body["code"]), (403, "verified_email_required"))
        self.assertEqual(self.staff("review_case", {"case_id": case["id"]}, role="administrator")[0], 200)

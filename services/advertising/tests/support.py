"""Shared test helpers: call the dispatcher exactly as the Gateway's signed envelope would."""
import json
from datetime import timedelta
from uuid import uuid4

from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from service.api import dispatch
from service.models import Advertiser, AdvertisingGrant, CreativeVersion
from service.step_up import action_digest

PLACEMENT = "6f1c2a52-6c43-4f2e-9a4f-0b8f6d3c1e01"
POLICY = {"max_open_advertisers_per_account": 3, "max_active_members_per_advertiser": 4,
          "max_pending_invitations_per_advertiser": 3, "invitation_ttl_hours": 72,
          "max_verification_submissions": 2, "verification_evidence_kinds": ["contact_channel", "declaration"],
          "verification_reason_codes": ["evidence_sufficient", "evidence_insufficient", "contact_unconfirmed"],
          "verification_policy_version": "ad_verification_v1",
          "enforcement_reason_codes": ["fraud_signal", "policy_breach", "appeal_upheld"],
          # AD E3 test fixtures only (DR-AD-21 to 27, 30 and 62 are undecided; production has no defaults).
          "campaign_currencies": [{"code": "USD", "exponent": 2, "min_total_minor": 1000,
                                   "max_total_minor": 10_000_000}],
          "campaign_max_flight_days": 30, "campaign_min_start_lead_hours": 24,
          "approved_placement_ids": [PLACEMENT], "creative_headline_max_length": 40,
          "creative_body_max_length": 120,
          "creative_reserved_terms": ["sponsored", "advertisement", "kolovibe", "paid_partnership"],
          "creative_text_scripts": ["latin"],
          "campaign_review_reason_codes": ["policy_compliant", "schedule_unrealistic", "prohibited_category"],
          "campaign_review_policy_version": "ad_campaign_review_v1",
          "creative_review_reason_codes": ["policy_compliant", "prohibited_category", "misleading_claim",
                                           "impersonation", "unsafe_destination"],
          "creative_review_policy_version": "ad_creative_review_v1",
          "destination_blocked_hosts": ["bit.ly", "t.co", "redirect.example.com"]}


def proof(operation_id, resource_id, command):
    """The attestation the Gateway sends after Identity accepted a step-up proof for exactly this command."""
    return {"purpose": operation_id, "resource_id": None if resource_id is None else str(resource_id),
            "action_digest": action_digest(operation_id, command)}


@override_settings(ADVERTISING_POLICY=POLICY)
class AdvertisingTestCase(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.n = 0

    def call(self, operation, data=None, *, actor=None, role="viewer", mfa=False, verified=True, key="auto",
             caller="gateway", envelope=None, step_up=None):
        self.n += 1
        if key == "auto":
            key = f"idem-key-{self.n:016d}"
        body = envelope if envelope is not None else {
            "actor_id": str(actor or uuid4()), "role": role, "mfa_verified": mfa, "email_verified": verified,
            "idempotency_key": key, "origin": None, "data": data or {}, "step_up": step_up}
        request = self.factory.post(f"/internal/advertising/{operation}", json.dumps(body), content_type="application/json")
        request.service_caller = caller
        response = dispatch(request, operation)
        return response.status_code, (json.loads(response.content) if response.content else None)

    def entitle(self, account):
        AdvertisingGrant.objects.create(account_id=account, grant="advertiser_registration", reason_code="pilot_cohort",
                                   requested_by_account_id=uuid4(), approved_by_account_id=uuid4())

    def register(self, account=None, name="Monrovia Live"):
        account = account or uuid4()
        if not AdvertisingGrant.objects.filter(account_id=account, grant="advertiser_registration").exists():
            self.entitle(account)
        status, body = self.call("advertiser_register", {"display_name": name}, actor=account)
        assert status == 202, (status, body)
        return account, body

    def add_member(self, owner, advertiser_id, role="manager", account=None):
        account = account or uuid4()
        status, body = self.call("invitation_create", {"advertiser_id": advertiser_id, "role": role}, actor=owner)
        assert status == 202, (status, body)
        status, member = self.call("invitation_redeem", {"code": body["code"]}, actor=account)
        assert status == 202, (status, member)
        return account, member


def future(hours):
    return (timezone.now() + timedelta(hours=hours)).isoformat()


class CampaignTestCase(AdvertisingTestCase):
    """A verified advertiser with an owner, a manager and an analyst, and an ad reviewer who belongs to none of it."""

    def setUp(self):
        super().setUp()
        self.owner, advertiser = self.register()
        self.org = advertiser["id"]
        Advertiser.objects.filter(pk=self.org).update(state="verified", verification_state="approved")
        self.manager, _ = self.add_member(self.owner, self.org, "manager")
        self.analyst, _ = self.add_member(self.owner, self.org, "analyst")
        self.reviewer = uuid4()
        self.ad_review_grant(self.reviewer)

    def ad_review_grant(self, account, scope=None):
        AdvertisingGrant.objects.create(account_id=account, grant="ad_review", scope_id=scope,
                                        reason_code="reviewer_rota", requested_by_account_id=uuid4(),
                                        approved_by_account_id=uuid4())

    def campaign_body(self, **extra):
        return {"advertiser_id": self.org, "name": "Harmattan sale", "starts_at": future(48), "ends_at": future(240),
                "placement_id": PLACEMENT, "budget": {"amount": "250.00", "currency": "USD"}, **extra}

    def create_campaign(self, actor=None, **extra):
        status, body = self.call("campaign_create", self.campaign_body(**extra), actor=actor or self.owner)
        assert status == 202, (status, body)
        return body

    def get_campaign(self, campaign):
        return self.call("campaign_get", {"advertiser_id": self.org, "campaign_id": campaign["id"]},
                         actor=self.owner)[1]

    def creative_body(self, campaign, **extra):
        return {"advertiser_id": self.org, "campaign_id": campaign["id"], "headline": "Fresh bread daily",
                "body": "Baked every morning on Broad Street.",
                "destination": {"kind": "business_listing", "ref": str(uuid4())}, **extra}

    def create_creative(self, campaign, actor=None, **extra):
        status, body = self.call("creative_create", self.creative_body(campaign, **extra), actor=actor or self.owner)
        assert status == 202, (status, body)
        return body

    def versions(self, campaign, creative, actor=None):
        status, body = self.call("creative_version_list", {"advertiser_id": self.org, "campaign_id": campaign["id"],
                                                           "creative_id": creative["id"]}, actor=actor or self.owner)
        assert status == 200, (status, body)
        return sorted(body["items"], key=lambda row: CreativeVersion.objects.get(pk=row["id"]).number)

    def submit_version(self, campaign, creative, row, actor=None):
        return self.call("creative_version_submit", {"advertiser_id": self.org, "campaign_id": campaign["id"],
                                                     "creative_id": creative["id"], "version_id": row["id"],
                                                     "version": row["version"]}, actor=actor or self.owner)

    def staff(self, operation, data, actor=None, role="moderator", **kwargs):
        return self.call(operation, data, actor=actor or self.reviewer, role=role, mfa=True, **kwargs)

    def review(self, kind, item_id, outcome="approve", reason="policy_compliant", actor=None):
        """Claim and decide a campaign or creative version; return the decision answer."""
        key = "campaign_id" if kind == "campaign" else "version_id"
        status, case = self.staff(f"{kind}_review_case", {key: item_id}, actor)
        assert status == 200, (status, case)
        status, claimed = self.staff(f"{kind}_review_claim", {key: item_id, "version": case["version"]}, actor)
        assert status == 202, (status, claimed)
        return self.staff(f"{kind}_review_decide", {key: item_id, "outcome": outcome, "reason_code": reason,
                                                     "policy_version": f"ad_{kind}_review_v1",
                                                     "version": claimed["version"]}, actor)

    def submitted_creative(self, campaign):
        creative = self.create_creative(campaign)
        row = self.versions(campaign, creative)[0]
        status, submitted = self.submit_version(campaign, creative, row)
        assert status == 202, (status, submitted)
        return creative, submitted

    def approved_creative(self, campaign):
        creative, submitted = self.submitted_creative(campaign)
        status, decided = self.review("creative", submitted["id"])
        assert status == 202, (status, decided)
        return creative, decided

    def submit_campaign(self, campaign, actor=None):
        current = self.get_campaign(campaign)
        return self.call("campaign_submit", {"advertiser_id": self.org, "campaign_id": campaign["id"],
                                             "version": current["version"]}, actor=actor or self.owner)

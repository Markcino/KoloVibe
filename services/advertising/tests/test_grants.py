"""Administrator Advertising grants (AD-R-001, AD-R-005): list, create and revoke."""
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from service.models import AdvertisingGrant

from .support import AdvertisingTestCase, proof

LIST, CREATE, REVOKE = "p2_get_admin_ad_grants", "p2_post_admin_ad_grants", "p2_delete_admin_ad_grants_id"


class GrantTests(AdvertisingTestCase):
    def setUp(self):
        super().setUp()
        self.admin = uuid4()

    def create(self, data, *, actor=None, role="administrator", mfa=True, attest=True):
        return self.call("grant_create", data, actor=actor or self.admin, role=role, mfa=mfa,
                         step_up=proof(CREATE, None, data) if attest else None)

    def test_only_mfa_administrators_with_step_up(self):
        data = {"account_id": str(uuid4()), "grant": "advertiser_registration", "reason_code": "pilot_cohort"}
        self.assertEqual(self.create(data, role="moderator")[0], 403)
        self.assertEqual(self.create(data, mfa=False)[0], 403)
        self.assertEqual(self.create(data, role="viewer")[0], 403)
        status, body = self.create(data, attest=False)
        self.assertEqual((status, body["code"]), (403, "step_up_required"))
        status, body = self.create(data)
        self.assertEqual((status, body["state"], body["approved_by"]), (202, "active", str(self.admin)))

    def test_a_registration_grant_entitles_registration(self):
        account = uuid4()
        self.assertEqual(self.create({"account_id": str(account), "grant": "advertiser_registration",
                                      "reason_code": "pilot"})[0], 202)
        self.assertEqual(self.call("advertiser_register", {"display_name": "Granted"}, actor=account)[0], 202)

    def test_an_expired_grant_does_not_entitle_and_can_be_reissued(self):
        account = uuid4()
        self.entitle(account)
        AdvertisingGrant.objects.filter(account_id=account).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.call("advertiser_register", {"display_name": "Late"}, actor=account)[0], 403)
        status, _ = self.create({"account_id": str(account), "grant": "advertiser_registration", "reason_code": "renew"})
        self.assertEqual(status, 202)
        old = AdvertisingGrant.objects.filter(account_id=account, state="revoked").get()
        self.assertEqual(old.revoked_reason_code, "expired_replaced")

    def test_separation_of_duties(self):
        status, body = self.create({"account_id": str(self.admin), "grant": "ad_review", "reason_code": "x_y"})
        self.assertEqual((status, body["code"]), (409, "self_grant"))
        owner, advertiser = self.register()
        status, body = self.create({"account_id": str(owner), "grant": "advertiser_review", "reason_code": "assign",
                                    "scope_id": advertiser["id"]})
        self.assertEqual((status, body["code"]), (409, "reviewer_conflict"))
        status, body = self.create({"account_id": str(owner), "grant": "ad_fraud", "reason_code": "assign"})
        self.assertEqual((status, body["code"]), (409, "reviewer_conflict"))
        status, _ = self.create({"account_id": str(uuid4()), "grant": "advertiser_registration",
                                 "reason_code": "pilot", "scope_id": advertiser["id"]})
        self.assertEqual(status, 400)

    def test_duplicates_conflict_and_bad_input_is_refused(self):
        data = {"account_id": str(uuid4()), "grant": "ad_billing", "reason_code": "assign"}
        self.assertEqual(self.create(data)[0], 202)
        self.assertEqual(self.create(data)[1]["code"], "grant_exists")
        for bad in ({**data, "grant": "event_review"}, {**data, "reason_code": "Bad Code"},
                    {**data, "expires_at": (timezone.now() - timedelta(days=1)).isoformat()}, {**data, "extra": 1}):
            self.assertEqual(self.create(bad)[0], 400, bad)

    def test_any_administrator_may_revoke_any_grant_and_it_stops_entitling_at_once(self):
        account = uuid4()
        _, grant = self.create({"account_id": str(account), "grant": "advertiser_registration", "reason_code": "pilot"})
        data = {"grant_id": grant["id"]}
        self.assertEqual(self.call("grant_revoke", data, role="moderator", mfa=True,
                                   step_up=proof(REVOKE, grant["id"], data))[0], 403)
        self.assertEqual(self.call("grant_revoke", data, role="administrator", mfa=True)[1]["code"], "step_up_required")
        status, _ = self.call("grant_revoke", data, role="administrator", mfa=True,
                              step_up=proof(REVOKE, grant["id"], data))
        self.assertEqual(status, 204)
        revoked = AdvertisingGrant.objects.get(pk=grant["id"])
        self.assertEqual((revoked.state, revoked.revoked_reason_code, revoked.reason_code),
                         ("revoked", "administrator_revoked", "pilot"))
        self.assertEqual(self.call("advertiser_register", {"display_name": "Revoked"}, actor=account)[1]["code"],
                         "registration_grant_required")

    def test_list_needs_step_up_and_shows_expiry(self):
        _, grant = self.create({"account_id": str(uuid4()), "grant": "ad_review", "reason_code": "assign"})
        AdvertisingGrant.objects.filter(pk=grant["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.call("grant_list", {}, actor=self.admin, role="administrator", mfa=True)[0], 403)
        status, body = self.call("grant_list", {}, actor=self.admin, role="administrator", mfa=True,
                                 step_up=proof(LIST, None, {}))
        self.assertEqual((status, body["items"][0]["state"]), (200, "expired"))

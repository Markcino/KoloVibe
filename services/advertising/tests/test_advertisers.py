"""AD E1 advertiser registration and profile (AD-R-001, 002, 005)."""
from uuid import uuid4

from django.test import override_settings

from service.models import AuditEvent, Advertiser, AdvertiserMembership

from .support import POLICY, AdvertisingTestCase


class RegistrationTests(AdvertisingTestCase):
    def test_registration_without_a_grant_is_refused(self):
        status, body = self.call("advertiser_register", {"display_name": "No Grant"})
        self.assertEqual((status, body["code"]), (403, "registration_grant_required"))
        self.assertFalse(Advertiser.objects.exists())

    def test_the_caller_is_the_server_assigned_owner_and_the_state_is_server_set(self):
        account, body = self.register()
        self.assertEqual(body["membership_role"], "owner")
        self.assertEqual((body["state"], body["verification_state"], body["version"]),
                         ("pending_verification", "not_submitted", 1))
        membership = AdvertiserMembership.objects.get()
        self.assertEqual((membership.account_id, membership.role), (account, "owner"))
        self.assertEqual(set(AuditEvent.objects.values_list("kind", flat=True)),
                         {"advertising.advertiser_registered", "advertising.membership_granted"})

    def test_a_client_cannot_name_state_owner_or_verification(self):
        account = uuid4()
        self.entitle(account)
        for extra in ({"state": "verified"}, {"owner_id": str(uuid4())}, {"verification_state": "verified"}):
            status, _ = self.call("advertiser_register", {"display_name": "X", **extra}, actor=account)
            self.assertEqual(status, 400, extra)

    def test_a_retry_with_the_same_key_is_the_same_advertiser(self):
        account = uuid4()
        self.entitle(account)
        first = self.call("advertiser_register", {"display_name": "Once"}, actor=account, key="k" * 20)
        second = self.call("advertiser_register", {"display_name": "Once"}, actor=account, key="k" * 20)
        self.assertEqual(first, second)
        self.assertEqual(Advertiser.objects.count(), 1)
        status, body = self.call("advertiser_register", {"display_name": "Other"}, actor=account, key="k" * 20)
        self.assertEqual((status, body["code"]), (409, "idempotency_conflict"))

    def test_open_advertiser_limit_comes_from_policy(self):
        account = uuid4()
        for n in range(POLICY["max_open_advertisers_per_account"]):
            self.register(account, f"Org {n}")
        status, body = self.call("advertiser_register", {"display_name": "One too many"}, actor=account)
        self.assertEqual((status, body["code"]), (409, "advertiser_limit"))

    @override_settings(ADVERTISING_POLICY={})
    def test_missing_policy_fails_closed(self):
        account = uuid4()
        self.entitle(account)
        status, body = self.call("advertiser_register", {"display_name": "No policy"}, actor=account)
        self.assertEqual((status, body["code"]), (503, "policy_unavailable"))
        self.assertFalse(Advertiser.objects.exists())

    @override_settings(ADVERTISING_POLICY={**POLICY, "max_open_advertisers_per_account": 0})
    def test_out_of_bounds_policy_fails_closed(self):
        account = uuid4()
        self.entitle(account)
        status, body = self.call("advertiser_register", {"display_name": "Bad policy"}, actor=account)
        self.assertEqual((status, body["code"]), (503, "policy_unavailable"))

    def test_verified_email_is_required(self):
        account = uuid4()
        self.entitle(account)
        status, _ = self.call("advertiser_register", {"display_name": "X"}, actor=account, verified=False)
        self.assertEqual(status, 403)

    def test_moderators_and_administrators_cannot_hold_memberships(self):
        for role in ("moderator", "administrator"):
            account = uuid4()
            self.entitle(account)
            status, _ = self.call("advertiser_register", {"display_name": "X"}, actor=account, role=role, mfa=True)
            self.assertEqual(status, 403, role)
            _, advertiser = self.register()
            owner = AdvertiserMembership.objects.get(advertiser_id=advertiser["id"]).account_id
            status, invite = self.call("invitation_create", {"advertiser_id": advertiser["id"], "role": "manager"},
                                       actor=owner)
            status, _ = self.call("invitation_redeem", {"code": invite["code"]}, actor=account, role=role, mfa=True)
            self.assertEqual(status, 403, role)


class ProfileTests(AdvertisingTestCase):
    def test_every_member_reads_owner_and_manager_edit_and_strangers_get_404(self):
        owner, advertiser = self.register()
        manager, _ = self.add_member(owner, advertiser["id"], "manager")
        analyst, _ = self.add_member(owner, advertiser["id"], "analyst")
        for actor in (owner, manager, analyst):
            status, body = self.call("advertiser_get", {"advertiser_id": advertiser["id"]}, actor=actor)
            self.assertEqual(status, 200)
            self.assertNotIn("description", body)  # P2AdvertiserView has no description field
        self.assertEqual(self.call("advertiser_get", {"advertiser_id": advertiser["id"]}, actor=uuid4())[0], 404)
        status, _ = self.call("advertiser_update", {"advertiser_id": advertiser["id"], "display_name": "X"},
                              actor=analyst)
        self.assertEqual(status, 404)
        self.assertEqual(self.call("advertiser_get", {"advertiser_id": str(uuid4())}, actor=owner)[0], 404)
        status, body = self.call("advertiser_update", {"advertiser_id": advertiser["id"], "display_name": "Renamed",
                                                      "description": "Line one\nLine two"}, actor=manager)
        self.assertEqual((status, body["display_name"], body["version"], body["membership_role"]),
                         (200, "Renamed", 2, "manager"))

    def test_reviewers_cannot_register_or_join(self):
        from service.models import AdvertisingGrant
        reviewer = uuid4()
        self.entitle(reviewer)
        AdvertisingGrant.objects.create(account_id=reviewer, grant="ad_review", reason_code="assign",
                                        requested_by_account_id=uuid4(), approved_by_account_id=uuid4())
        status, body = self.call("advertiser_register", {"display_name": "Conflict"}, actor=reviewer)
        self.assertEqual((status, body["code"]), (409, "reviewer_conflict"))
        owner, advertiser = self.register()
        _, invite = self.call("invitation_create", {"advertiser_id": advertiser["id"], "role": "analyst"}, actor=owner)
        status, body = self.call("invitation_redeem", {"code": invite["code"]}, actor=reviewer)
        self.assertEqual((status, body["code"]), (409, "reviewer_conflict"))

    def test_lists_show_only_my_memberships_with_keyset_paging(self):
        owner = uuid4()
        ids = {self.register(owner, f"Org {n}")[1]["id"] for n in range(3)}
        self.register()  # someone else's
        status, first = self.call("advertiser_list_mine", {"limit": 2}, actor=owner)
        self.assertEqual((status, len(first["items"])), (200, 2))
        status, second = self.call("advertiser_list_mine", {"cursor": first["next_cursor"], "limit": 2}, actor=owner)
        self.assertIsNone(second["next_cursor"])
        self.assertEqual({o["id"] for o in first["items"] + second["items"]}, ids)

    def test_closed_and_suspended_advertisers_cannot_be_edited(self):
        owner, advertiser = self.register()
        for state in ("suspended", "closed"):
            Advertiser.objects.filter(pk=advertiser["id"]).update(state=state)
            status, body = self.call("advertiser_update", {"advertiser_id": advertiser["id"], "display_name": "X"},
                                     actor=owner)
            self.assertEqual((status, body["code"]), (409, f"advertiser_{state}"))

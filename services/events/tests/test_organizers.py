"""E1a organizer registration and profile (AC-EV-001, 002, 003)."""
from uuid import uuid4

from django.test import override_settings

from service.models import AuditEvent, Organizer, OrganizerMembership

from .support import POLICY, EventsTestCase


class RegistrationTests(EventsTestCase):
    def test_registration_without_a_grant_is_refused(self):
        status, body = self.call("organizer_register", {"display_name": "No Grant"})
        self.assertEqual((status, body["code"]), (403, "registration_grant_required"))
        self.assertFalse(Organizer.objects.exists())

    def test_the_caller_is_the_server_assigned_owner_and_the_state_is_server_set(self):
        account, body = self.register()
        self.assertEqual(body["membership_role"], "owner")
        self.assertEqual((body["state"], body["verification_state"], body["version"]),
                         ("pending_verification", "not_submitted", 1))
        membership = OrganizerMembership.objects.get()
        self.assertEqual((membership.account_id, membership.role), (account, "owner"))
        self.assertEqual(set(AuditEvent.objects.values_list("kind", flat=True)),
                         {"events.organizer_registered", "events.membership_granted"})

    def test_a_client_cannot_name_state_owner_or_verification(self):
        account = uuid4()
        self.entitle(account)
        for extra in ({"state": "verified"}, {"owner_id": str(uuid4())}, {"verification_state": "verified"}):
            status, _ = self.call("organizer_register", {"display_name": "X", **extra}, actor=account)
            self.assertEqual(status, 400, extra)

    def test_a_retry_with_the_same_key_is_the_same_organizer(self):
        account = uuid4()
        self.entitle(account)
        first = self.call("organizer_register", {"display_name": "Once"}, actor=account, key="k" * 20)
        second = self.call("organizer_register", {"display_name": "Once"}, actor=account, key="k" * 20)
        self.assertEqual(first, second)
        self.assertEqual(Organizer.objects.count(), 1)
        status, body = self.call("organizer_register", {"display_name": "Other"}, actor=account, key="k" * 20)
        self.assertEqual((status, body["code"]), (409, "idempotency_conflict"))

    def test_open_organizer_limit_comes_from_policy(self):
        account = uuid4()
        for n in range(POLICY["max_open_organizers_per_account"]):
            self.register(account, f"Org {n}")
        status, body = self.call("organizer_register", {"display_name": "One too many"}, actor=account)
        self.assertEqual((status, body["code"]), (409, "organizer_limit"))

    @override_settings(EVENTS_POLICY={})
    def test_missing_policy_fails_closed(self):
        account = uuid4()
        self.entitle(account)
        status, body = self.call("organizer_register", {"display_name": "No policy"}, actor=account)
        self.assertEqual((status, body["code"]), (503, "policy_unavailable"))
        self.assertFalse(Organizer.objects.exists())

    @override_settings(EVENTS_POLICY={**POLICY, "max_open_organizers_per_account": 0})
    def test_out_of_bounds_policy_fails_closed(self):
        account = uuid4()
        self.entitle(account)
        status, body = self.call("organizer_register", {"display_name": "Bad policy"}, actor=account)
        self.assertEqual((status, body["code"]), (503, "policy_unavailable"))

    def test_verified_email_is_required(self):
        account = uuid4()
        self.entitle(account)
        status, _ = self.call("organizer_register", {"display_name": "X"}, actor=account, verified=False)
        self.assertEqual(status, 403)

    def test_moderators_and_administrators_cannot_hold_memberships(self):
        for role in ("moderator", "administrator"):
            account = uuid4()
            self.entitle(account)
            status, _ = self.call("organizer_register", {"display_name": "X"}, actor=account, role=role, mfa=True)
            self.assertEqual(status, 403, role)
            _, organizer = self.register()
            owner = OrganizerMembership.objects.get(organizer_id=organizer["id"]).account_id
            status, invite = self.call("invitation_create", {"organizer_id": organizer["id"], "role": "manager"},
                                       actor=owner)
            status, _ = self.call("invitation_redeem", {"code": invite["code"]}, actor=account, role=role, mfa=True)
            self.assertEqual(status, 403, role)


class ProfileTests(EventsTestCase):
    def test_owner_and_manager_read_and_edit_checkin_and_strangers_get_404(self):
        owner, organizer = self.register()
        manager, _ = self.add_member(owner, organizer["id"], "manager")
        checkin, _ = self.add_member(owner, organizer["id"], "checkin")
        for actor in (owner, manager):
            status, body = self.call("organizer_get", {"organizer_id": organizer["id"]}, actor=actor)
            self.assertEqual(status, 200)
        for actor in (checkin, uuid4()):
            self.assertEqual(self.call("organizer_get", {"organizer_id": organizer["id"]}, actor=actor)[0], 404)
        self.assertEqual(self.call("organizer_get", {"organizer_id": str(uuid4())}, actor=owner)[0], 404)
        status, body = self.call("organizer_update", {"organizer_id": organizer["id"], "display_name": "Renamed",
                                                      "description": "Line one\nLine two"}, actor=manager)
        self.assertEqual((status, body["display_name"], body["version"], body["membership_role"]),
                         (200, "Renamed", 2, "manager"))

    def test_lists_show_only_my_memberships_with_keyset_paging(self):
        owner = uuid4()
        ids = {self.register(owner, f"Org {n}")[1]["id"] for n in range(3)}
        self.register()  # someone else's
        status, first = self.call("organizer_list_mine", {"limit": 2}, actor=owner)
        self.assertEqual((status, len(first["items"])), (200, 2))
        status, second = self.call("organizer_list_mine", {"cursor": first["next_cursor"], "limit": 2}, actor=owner)
        self.assertIsNone(second["next_cursor"])
        self.assertEqual({o["id"] for o in first["items"] + second["items"]}, ids)

    def test_dashboard_counts_members_and_pending_invitations(self):
        owner, organizer = self.register()
        self.add_member(owner, organizer["id"], "checkin")
        self.call("invitation_create", {"organizer_id": organizer["id"], "role": "manager"}, actor=owner)
        status, body = self.call("organizer_dashboard", {"organizer_id": organizer["id"]}, actor=owner)
        self.assertEqual(status, 200)
        self.assertEqual(body["counts"], {"members_owner": 1, "members_manager": 0, "members_checkin": 1,
                                          "invitations_pending": 1})

    def test_closed_and_suspended_organizers_cannot_be_edited(self):
        owner, organizer = self.register()
        for state in ("suspended", "closed"):
            Organizer.objects.filter(pk=organizer["id"]).update(state=state)
            status, body = self.call("organizer_update", {"organizer_id": organizer["id"], "display_name": "X"},
                                     actor=owner)
            self.assertEqual((status, body["code"]), (409, f"organizer_{state}"))

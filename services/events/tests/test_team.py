"""E1a team: invitations, redemption, role change, removal and closure (AC-EV-005, 007; EV-R-005)."""
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from service.models import AuditEvent, Organizer, OrganizerInvitation, OrganizerMembership

from .support import POLICY, EventsTestCase, proof

PATCH_MEMBER = "p2_patch_organizers_id_members_member"
DELETE_MEMBER = "p2_delete_organizers_id_members_member"
CLOSE = "p2_post_organizers_id_close"


class InvitationTests(EventsTestCase):
    def setUp(self):
        super().setUp()
        self.owner, self.organizer = self.register()
        self.org = self.organizer["id"]

    def test_code_is_returned_once_stored_hashed_and_a_replay_does_not_reissue_it(self):
        status, body = self.call("invitation_create", {"organizer_id": self.org, "role": "checkin"},
                                 actor=self.owner, key="r" * 20)
        self.assertEqual(status, 202)
        self.assertEqual(set(body), {"id", "code", "expires_at", "role"})
        self.assertGreaterEqual(len(body["code"]), 32)
        stored = OrganizerInvitation.objects.get()
        self.assertNotIn(body["code"], stored.code_digest)
        status, again = self.call("invitation_create", {"organizer_id": self.org, "role": "checkin"},
                                  actor=self.owner, key="r" * 20)
        self.assertEqual((status, again["code"]), (409, "invitation_secret_unavailable"))
        self.assertEqual(OrganizerInvitation.objects.count(), 1)

    def test_only_manager_and_checkin_can_be_invited(self):
        for role in ("owner", "analyst", "staff"):
            status, _ = self.call("invitation_create", {"organizer_id": self.org, "role": role}, actor=self.owner)
            self.assertEqual(status, 400, role)

    def test_only_owners_invite(self):
        manager, _ = self.add_member(self.owner, self.org, "manager")
        status, _ = self.call("invitation_create", {"organizer_id": self.org, "role": "checkin"}, actor=manager)
        self.assertEqual(status, 404)

    def test_requested_expiry_must_be_in_the_future_and_within_the_policy_lifetime(self):
        now = timezone.now()
        for when in (now - timedelta(minutes=1), now + timedelta(hours=POLICY["invitation_ttl_hours"] + 1)):
            status, _ = self.call("invitation_create", {"organizer_id": self.org, "role": "manager",
                                                        "expires_at": when.isoformat()}, actor=self.owner)
            self.assertEqual(status, 400)
        status, _ = self.call("invitation_create", {"organizer_id": self.org, "role": "manager",
                                                    "expires_at": "2030-01-01T00:00:00"}, actor=self.owner)
        self.assertEqual(status, 400)  # naive time
        status, body = self.call("invitation_create", {"organizer_id": self.org, "role": "manager",
                                                       "expires_at": (now + timedelta(hours=1)).isoformat()},
                                 actor=self.owner)
        self.assertEqual(status, 202)

    def test_codes_are_single_use_and_unknown_used_revoked_and_expired_look_the_same(self):
        _, body = self.call("invitation_create", {"organizer_id": self.org, "role": "manager"}, actor=self.owner)
        member = uuid4()
        status, view = self.call("invitation_redeem", {"code": body["code"]}, actor=member)
        self.assertEqual((status, view["role"], view["state"], view["account_id"]), (202, "manager", "active", str(member)))
        answers = [self.call("invitation_redeem", {"code": body["code"]})]
        answers.append(self.call("invitation_redeem", {"code": "x" * 43}))
        _, revoked = self.call("invitation_create", {"organizer_id": self.org, "role": "manager"}, actor=self.owner)
        self.assertEqual(self.call("invitation_revoke", {"organizer_id": self.org, "invitation_id": revoked["id"]},
                                   actor=self.owner)[0], 204)
        answers.append(self.call("invitation_redeem", {"code": revoked["code"]}))
        _, expired = self.call("invitation_create", {"organizer_id": self.org, "role": "manager"}, actor=self.owner)
        OrganizerInvitation.objects.filter(pk=expired["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        answers.append(self.call("invitation_redeem", {"code": expired["code"]}))
        self.assertEqual({(s, b["code"]) for s, b in answers}, {(404, "invitation_unavailable")})

    def test_a_member_cannot_redeem_twice_and_team_limit_holds(self):
        manager, _ = self.add_member(self.owner, self.org, "manager")
        _, body = self.call("invitation_create", {"organizer_id": self.org, "role": "checkin"}, actor=self.owner)
        status, err = self.call("invitation_redeem", {"code": body["code"]}, actor=manager)
        self.assertEqual((status, err["code"]), (409, "already_member"))
        # members (2) + pending (1) = 3; the policy allows 4, so one more invitation, then the limit.
        self.assertEqual(self.call("invitation_create", {"organizer_id": self.org, "role": "checkin"},
                                   actor=self.owner)[0], 202)
        status, err = self.call("invitation_create", {"organizer_id": self.org, "role": "checkin"}, actor=self.owner)
        self.assertEqual((status, err["code"]), (409, "team_limit"))

    def test_redemption_is_throttled(self):
        statuses = [self.call("invitation_redeem", {"code": "y" * 43}, actor=self.owner)[0] for _ in range(11)]
        self.assertEqual(statuses[-1], 429)

    def test_closed_or_suspended_organizer_invitations_are_unavailable(self):
        _, body = self.call("invitation_create", {"organizer_id": self.org, "role": "manager"}, actor=self.owner)
        Organizer.objects.filter(pk=self.org).update(state="suspended")
        self.assertEqual(self.call("invitation_redeem", {"code": body["code"]})[0], 404)
        status, err = self.call("invitation_create", {"organizer_id": self.org, "role": "manager"}, actor=self.owner)
        self.assertEqual((status, err["code"]), (409, "organizer_suspended"))

    def test_member_list_is_paged_and_for_owner_and_manager_only(self):
        manager, _ = self.add_member(self.owner, self.org, "manager")
        checkin, _ = self.add_member(self.owner, self.org, "checkin")
        status, body = self.call("member_list", {"organizer_id": self.org, "limit": 2}, actor=manager)
        self.assertEqual((status, len(body["items"])), (200, 2))
        self.assertIsNotNone(body["next_cursor"])
        self.assertEqual(self.call("member_list", {"organizer_id": self.org}, actor=checkin)[0], 404)


class StepUpTests(EventsTestCase):
    def setUp(self):
        super().setUp()
        self.owner, organizer = self.register()
        self.org = organizer["id"]
        self.manager, self.member = self.add_member(self.owner, self.org, "manager")

    def patch(self, role, version=1, step_up="proof", actor=None):
        data = {"organizer_id": self.org, "member_id": self.member["id"], "role": role, "version": version}
        attestation = proof(PATCH_MEMBER, self.org, data) if step_up == "proof" else step_up
        return self.call("member_update", data, actor=actor or self.owner, step_up=attestation)

    def test_role_change_fails_closed_without_a_proof_for_exactly_this_command(self):
        data = {"organizer_id": self.org, "member_id": self.member["id"], "role": "checkin", "version": 1}
        wrong = [None, proof(PATCH_MEMBER, uuid4(), data), proof(DELETE_MEMBER, self.org, data),
                 proof(PATCH_MEMBER, self.org, {**data, "role": "owner"})]
        for attestation in wrong:
            status, body = self.patch("checkin", step_up=attestation)
            self.assertEqual((status, body["code"]), (403, "step_up_required"))
        self.assertEqual(OrganizerMembership.objects.get(pk=self.member["id"]).role, "manager")

    def test_role_change_with_proof_and_version(self):
        status, body = self.patch("checkin")
        self.assertEqual((status, body["role"]), (200, "checkin"))
        status, body = self.patch("owner", version=1)
        self.assertEqual((status, body["code"]), (409, "stale_version"))
        self.assertIn("events.membership_role_changed", AuditEvent.objects.values_list("kind", flat=True))

    def test_managers_cannot_change_roles_even_with_a_proof(self):
        self.assertEqual(self.patch("owner", actor=self.manager)[0], 404)

    def test_the_last_owner_cannot_be_demoted_or_removed(self):
        owner_member = OrganizerMembership.objects.get(organizer_id=self.org, account_id=self.owner)
        data = {"organizer_id": self.org, "member_id": str(owner_member.id), "role": "manager", "version": 1}
        status, body = self.call("member_update", data, actor=self.owner, step_up=proof(PATCH_MEMBER, self.org, data))
        self.assertEqual((status, body["code"]), (409, "last_owner"))
        data = {"organizer_id": self.org, "member_id": str(owner_member.id)}
        status, body = self.call("member_remove", data, actor=self.owner, step_up=proof(DELETE_MEMBER, self.org, data))
        self.assertEqual((status, body["code"]), (409, "last_owner"))

    def test_removal_with_proof_ends_access_at_once(self):
        data = {"organizer_id": self.org, "member_id": self.member["id"]}
        self.assertEqual(self.call("member_remove", data, actor=self.owner)[1]["code"], "step_up_required")
        status, _ = self.call("member_remove", data, actor=self.owner, step_up=proof(DELETE_MEMBER, self.org, data))
        self.assertEqual(status, 204)
        self.assertEqual(self.call("organizer_get", {"organizer_id": self.org}, actor=self.manager)[0], 404)

    def test_close_needs_proof_and_version_revokes_pending_invitations_and_stops_edits(self):
        _, invite = self.call("invitation_create", {"organizer_id": self.org, "role": "checkin"}, actor=self.owner)
        data = {"organizer_id": self.org, "version": 1, "reason_code": "no_longer_trading"}
        self.assertEqual(self.call("organizer_close", data, actor=self.owner)[1]["code"], "step_up_required")
        status, body = self.call("organizer_close", data, actor=self.owner, step_up=proof(CLOSE, self.org, data))
        self.assertEqual((status, body["state"], body["version"]), (202, "closed", 2))
        self.assertIsNotNone(OrganizerInvitation.objects.get(pk=invite["id"]).revoked_at)
        self.assertEqual(self.call("invitation_redeem", {"code": invite["code"]})[0], 404)
        data = {"organizer_id": self.org, "version": 2}
        status, body = self.call("organizer_close", data, actor=self.owner, step_up=proof(CLOSE, self.org, data))
        self.assertEqual((status, body["code"]), (409, "organizer_closed"))

    def test_a_suspended_organizer_cannot_close_itself_out_of_enforcement(self):
        Organizer.objects.filter(pk=self.org).update(state="suspended")
        data = {"organizer_id": self.org, "version": 1}
        status, body = self.call("organizer_close", data, actor=self.owner, step_up=proof(CLOSE, self.org, data))
        self.assertEqual((status, body["code"]), (409, "organizer_suspended"))

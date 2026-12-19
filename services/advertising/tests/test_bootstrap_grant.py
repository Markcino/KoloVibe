"""Audit BE-02: the one-time bootstrap of the first Advertising reviewer grant."""
import io
import json
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError

from service.models import AdvertisingGrant, AuditDelivery, AuditEvent

from .support import AdvertisingTestCase


class BootstrapGrantTests(AdvertisingTestCase):
    def setUp(self):
        super().setUp()
        self.account, self.approver = str(uuid4()), str(uuid4())

    def run_command(self, *extra, account=None, approver=None, grant="ad_review", reference="OWNER-2026-12-19/ads"):
        out = io.StringIO()
        call_command("bootstrap_advertising_grant", "--account-id", account or self.account,
                     "--approved-by", approver or self.approver, "--grant", grant,
                     "--approval-reference", reference, *extra, stdout=out)
        return json.loads(out.getvalue())

    def test_dry_run_by_default_changes_nothing(self):
        result = self.run_command()
        self.assertEqual(result["status"], "dry-run")
        self.assertFalse(AdvertisingGrant.objects.exists())
        self.assertFalse(AuditEvent.objects.exists())

    def test_apply_creates_one_audited_grant_attributed_to_the_approver(self):
        result = self.run_command("--apply")
        grant = AdvertisingGrant.objects.get()
        self.assertEqual(result["status"], "granted")
        self.assertEqual(result["grant_id"], str(grant.id))
        self.assertEqual((str(grant.account_id), grant.grant, grant.scope_id, grant.state),
                         (self.account, "ad_review", None, "active"))
        self.assertEqual((str(grant.requested_by_account_id), str(grant.approved_by_account_id)),
                         (self.approver, self.approver))
        self.assertEqual(grant.reason_code, "owner_bootstrap:OWNER-2026-12-19/ads")
        event = AuditEvent.objects.get()
        self.assertEqual((event.kind, str(event.actor_id), event.subject_type, str(event.subject_id)),
                         ("advertising.grant_created", self.approver, "account", self.account))
        self.assertEqual(result["audit_event_id"], str(event.id))
        self.assertTrue(AuditDelivery.objects.filter(event=event).exists())

    def test_refused_once_any_grant_exists_even_a_revoked_one(self):
        self.run_command("--apply")
        with self.assertRaisesMessage(CommandError, "already exists"):
            self.run_command("--apply", account=str(uuid4()))
        AdvertisingGrant.objects.update(state="revoked")
        with self.assertRaisesMessage(CommandError, "already exists"):
            self.run_command(account=str(uuid4()))
        self.assertEqual(AdvertisingGrant.objects.count(), 1)

    def test_self_grant_registration_entitlement_and_bad_input_are_refused(self):
        with self.assertRaisesMessage(CommandError, "own account"):
            self.run_command("--apply", approver=self.account)
        with self.assertRaises(CommandError):
            self.run_command("--apply", grant="advertiser_registration")
        for reference in ("", "x", "bad reference!", "a" * 80):
            with self.subTest(reference=reference), self.assertRaises(CommandError):
                self.run_command("--apply", reference=reference)
        for bad in ("not-a-uuid", str(uuid4()).upper()):
            with self.subTest(bad=bad), self.assertRaises(CommandError):
                self.run_command("--apply", account=bad)
        self.assertFalse(AdvertisingGrant.objects.exists())

    def test_a_current_or_past_advertiser_member_is_refused(self):
        owner, advertiser = self.register()
        AdvertisingGrant.objects.all().delete()  # the registration entitlement the fixture needed
        with self.assertRaisesMessage(CommandError, "member"):
            self.run_command("--apply", account=str(owner))
        with self.assertRaisesMessage(CommandError, "member"):
            self.run_command("--apply", "--scope-id", advertiser["id"], account=str(owner))
        self.assertFalse(AdvertisingGrant.objects.exists())

    def test_a_scoped_grant_names_its_advertiser(self):
        scope = str(uuid4())
        self.run_command("--apply", "--scope-id", scope, grant="ad_fraud")
        self.assertEqual(str(AdvertisingGrant.objects.get().scope_id), scope)

"""Audit BE-02: the one-time operator step that creates the first Events grant for a named MFA administrator."""
import io
from uuid import UUID, uuid4

from django.core.management import CommandError, call_command

from service.models import AuditEvent, EventsGrant

from .support import EventsTestCase

NIL = UUID(int=0)


class BootstrapGrantTests(EventsTestCase):
    def bootstrap(self, account, grant="refund_review", confirm=True, **options):
        out = io.StringIO()
        args = ["bootstrap_events_grant", "--account-id", str(account), "--grant", grant,
                "--reason-code", options.pop("reason", "initial_setup")]
        if confirm:
            args.append("--confirm-mfa-administrator")
        for name, value in options.items():
            args += [f"--{name.replace('_', '-')}", str(value)]
        call_command(*args, stdout=out)
        return out.getvalue().strip()

    def test_the_first_grant_is_created_once_by_the_operator_and_audited(self):
        administrator = uuid4()
        output = self.bootstrap(administrator)
        grant = EventsGrant.objects.get()
        self.assertEqual(output, f"Created Events grant {grant.id} (refund_review) for account {administrator}")
        self.assertEqual((grant.account_id, grant.grant, grant.scope_id, grant.state, grant.reason_code,
                          grant.requested_by_account_id, grant.approved_by_account_id),
                         (administrator, "refund_review", None, "active", "initial_setup", NIL, NIL))
        event = AuditEvent.objects.get(kind="events.grant_bootstrapped")
        self.assertEqual((event.actor_id, event.subject_type, event.subject_id), (NIL, "account", administrator))
        with self.assertRaisesMessage(CommandError, "An active Events grant already exists"):
            self.bootstrap(uuid4(), grant="dispute_review")
        with self.assertRaisesMessage(CommandError, "An active Events grant already exists"):
            self.bootstrap(administrator, grant="fraud_review")
        self.assertEqual(EventsGrant.objects.count(), 1)

    def test_any_active_grant_made_through_the_api_also_blocks_it(self):
        self.entitle(uuid4())  # an organizer_registration grant
        with self.assertRaises(CommandError):
            self.bootstrap(uuid4())
        self.assertFalse(AuditEvent.objects.filter(kind="events.grant_bootstrapped").exists())

    def test_after_every_grant_is_revoked_it_may_run_again(self):
        EventsGrant.objects.create(account_id=uuid4(), grant="refund_review", reason_code="x", state="revoked",
                                   requested_by_account_id=uuid4(), approved_by_account_id=uuid4())
        self.bootstrap(uuid4(), grant="dispute_review")
        self.assertEqual(EventsGrant.objects.filter(state="active").count(), 1)

    def test_it_refuses_without_confirmation_bad_input_registration_or_a_conflicted_account(self):
        with self.assertRaisesMessage(CommandError, "--confirm-mfa-administrator"):
            self.bootstrap(uuid4(), confirm=False)
        for account, options in (("nope", {}), (NIL, {}), (uuid4(), {"reason": "Not A Code"}),
                                 (uuid4(), {"scope_id": "nope"})):
            with self.subTest(account=account, options=options), self.assertRaises(CommandError):
                self.bootstrap(account, **options)
        with self.assertRaises(CommandError):  # the registration entitlement is not a reviewer grant
            self.bootstrap(uuid4(), grant="organizer_registration")
        owner, body = self.register()
        organizer = body["id"]
        EventsGrant.objects.update(state="revoked")  # only the owner's used registration entitlement existed
        with self.assertRaisesMessage(CommandError, "member of an organizer in scope"):
            self.bootstrap(owner, scope_id=organizer)
        self.assertFalse(EventsGrant.objects.filter(state="active").exists())
        scoped = uuid4()
        self.bootstrap(scoped, scope_id=organizer)
        self.assertEqual(str(EventsGrant.objects.get(account_id=scoped).scope_id), organizer)

"""Audit BE-02: a one-time operator step that creates the first Events grant, for a named MFA administrator account.

Administrators create every other grant through the Gateway (MFA, verified session and step-up; no administrator
grants to themselves). Before any grant exists, nobody holds a reviewer grant, so this command creates exactly one,
and only while no active Events grant exists at all: once any grant is active it refuses, and every later grant goes
through the API and its separation rules. It never revokes, changes or replaces a grant.

Events has no account store, so the operator first confirms at Identity that the account is an active administrator
with MFA enabled, and says so with --confirm-mfa-administrator. The grant also confers nothing on its own: every
review operation still requires an MFA moderator or administrator session with a verified email at the Gateway and
in Events, the reviewer separation rules (never a current or past member of the organizer, never the buyer or
requester) and step-up where the contract requires it.

The grant's requester and approver are recorded as the operator (the nil account id, as for scheduled jobs), with the
reason code given, and the step leaves Audit evidence (events.grant_bootstrapped). Prints ids only.
"""
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from service import authz, security_audit
from service.errors import ApiError
from service.models import EventsGrant
from service.validation import code_text

OPERATOR = UUID(int=0)
KINDS = tuple(kind for kind in EventsGrant.Kind.values if kind != EventsGrant.Kind.ORGANIZER_REGISTRATION)
LOCK = 0x6576_7473_6772_6e74 & 0x7FFF_FFFF_FFFF_FFFF  # one advisory lock key for this command (PostgreSQL)


def _uuid(value, name):
    try:
        return UUID(value)
    except (TypeError, ValueError):
        raise CommandError(f"Give {name} as a UUID") from None


class Command(BaseCommand):
    help = "One-time operator step: create the first Events reviewer grant for a named MFA administrator account."

    def add_arguments(self, parser):
        parser.add_argument("--account-id", required=True, help="The administrator account (Identity account id).")
        parser.add_argument("--grant", required=True, choices=KINDS)
        parser.add_argument("--scope-id", help="An organizer id; omitted, the grant covers every organizer.")
        parser.add_argument("--reason-code", required=True, help="A lowercase code, such as initial_setup.")
        parser.add_argument("--confirm-mfa-administrator", action="store_true",
                            help="Confirms the account was checked at Identity: an active administrator with MFA.")

    def handle(self, *args, account_id, grant, scope_id, reason_code, confirm_mfa_administrator, **options):
        if not confirm_mfa_administrator:
            raise CommandError("Check at Identity that the account is an active MFA administrator, then pass "
                               "--confirm-mfa-administrator")
        account = _uuid(account_id, "--account-id")
        scope = _uuid(scope_id, "--scope-id") if scope_id is not None else None
        if account == OPERATOR:
            raise CommandError("Name a real administrator account")
        try:
            reason = code_text(reason_code)
        except ApiError:
            raise CommandError("Give the reason as a lowercase code") from None
        with transaction.atomic():
            if connection.vendor == "postgresql":  # two operators at once cannot both create a "first" grant
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_xact_lock(%s)", [LOCK])
            if EventsGrant.objects.filter(state=EventsGrant.State.ACTIVE).exists():
                raise CommandError("An active Events grant already exists; administrators create further grants "
                                   "through the Gateway (MFA and step-up). Nothing was changed.")
            if authz.ever_member(account, scope):
                raise CommandError("The account is or was a member of an organizer in scope. Nothing was changed.")
            created = EventsGrant.objects.create(account_id=account, grant=grant, scope_id=scope, reason_code=reason,
                                                 requested_by_account_id=OPERATOR, approved_by_account_id=OPERATOR)
            security_audit.record("events.grant_bootstrapped", OPERATOR, "account", account)
        self.stdout.write(f"Created Events grant {created.id} ({grant}) for account {account}")

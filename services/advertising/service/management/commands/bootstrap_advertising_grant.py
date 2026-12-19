"""Bootstrap the first Advertising grant (audit BE-02), once, when no Advertising grant has ever existed.

Every later grant goes through the API: an MFA administrator with an Identity step-up proof (grant_create). This
command exists only so the first reviewer grant can be issued before any administrator has used that path, and it
refuses as soon as any grant row (active, revoked or expired) exists.

It keeps the API's rules: a reviewer grant kind only (never the advertiser registration entitlement), no self-grant
(the approving administrator and the grantee are distinct accounts, also a database constraint), and no grant to an
account that is or was a member of an advertiser in scope. It is a dry run unless --apply is given, needs a bounded
owner approval reference, and on apply writes the same audited `advertising.grant_created` evidence as the API, in
the same transaction, with the approving administrator as the actor.

Advertising holds no Identity data, so it cannot itself verify that the named accounts are MFA administrators or
staff: the operator confirms that in Identity before running this (see the service README). A grant confers nothing
on its own: every operation that reads it also requires an MFA moderator or administrator session with a verified
email, attested by the Gateway from Identity on each request.
"""
import json
import re
import uuid

from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection, transaction

from service import authz, security_audit
from service.models import AdvertisingGrant

REVIEWER_KINDS = tuple(kind for kind in AdvertisingGrant.Kind.values
                       if kind != AdvertisingGrant.Kind.ADVERTISER_REGISTRATION)
APPROVAL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{3,63}")
REASON_PREFIX = "owner_bootstrap:"


def _uuid(value, name):
    try:
        parsed = uuid.UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise CommandError(f"--{name} must be a canonical UUID") from None
    if str(parsed) != value:
        raise CommandError(f"--{name} must be a canonical UUID")
    return parsed


class Command(BaseCommand):
    help = "Plan or apply the first Advertising reviewer grant when no Advertising grant exists"

    def add_arguments(self, parser):
        parser.add_argument("--account-id", required=True, help="Grantee: an MFA administrator or moderator")
        parser.add_argument("--approved-by", required=True, help="The approving MFA administrator (not the grantee)")
        parser.add_argument("--grant", required=True, choices=REVIEWER_KINDS)
        parser.add_argument("--scope-id", help="One advertiser; omitted means every advertiser")
        parser.add_argument("--approval-reference", required=True, help="The owner approval record")
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        account = _uuid(options["account_id"], "account-id")
        approver = _uuid(options["approved_by"], "approved-by")
        scope = None if options.get("scope_id") is None else _uuid(options["scope_id"], "scope-id")
        approval = options["approval_reference"]
        if not isinstance(approval, str) or APPROVAL.fullmatch(approval) is None:
            raise CommandError("A bounded owner approval reference is required")
        if account == approver:
            raise CommandError("An administrator cannot approve a grant to their own account")
        kind = options["grant"]
        result = {"account_id": str(account), "approved_by": str(approver), "grant": kind,
                  "scope_id": None if scope is None else str(scope), "approval_reference": approval}
        try:
            with transaction.atomic():
                # Serialize concurrent bootstraps (and a concurrent API grant) so "no grant exists" stays true until
                # this transaction commits. SQLite, used only locally, serializes writers by itself.
                if connection.vendor == "postgresql":
                    with connection.cursor() as cursor:
                        cursor.execute("LOCK TABLE %s IN SHARE ROW EXCLUSIVE MODE"
                                       % connection.ops.quote_name(AdvertisingGrant._meta.db_table))
                if AdvertisingGrant.objects.exists():
                    raise CommandError("An Advertising grant already exists; use the administrator API")
                if authz.ever_member(account, scope):
                    raise CommandError("The account is or was a member of an advertiser in scope")
                if not options["apply"]:
                    result["status"] = "dry-run"
                else:
                    grant = AdvertisingGrant.objects.create(
                        account_id=account, grant=kind, scope_id=scope, reason_code=REASON_PREFIX + approval,
                        requested_by_account_id=approver, approved_by_account_id=approver)
                    event = security_audit.record("advertising.grant_created", approver, "account", account)
                    result.update(status="granted", grant_id=str(grant.id), audit_event_id=str(event.id))
        except DatabaseError:
            raise CommandError("Bootstrap failed; no grant committed") from None
        self.stdout.write(json.dumps(result, sort_keys=True))

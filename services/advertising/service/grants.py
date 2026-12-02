"""Administrator-issued Advertising grants: reviewer scopes and the advertiser registration entitlement (AD-R-001).

Administrator only, with MFA and step-up (DOC-205). Separation of duties: no administrator grants to themselves
(also a database constraint); a reviewer grant is refused for an account that holds or held a membership of the
scoped advertiser, or of any advertiser when unscoped. Revocation is administrator-only, may remove any grant
including another administrator's, and applies to every later check at once. DOC-205 lacked the revoke route; it
was added as a delegated contract correction mirroring Events (DEC-P2-24, O-E02-3; see the contract-update results).
"""
from django.db import transaction
from django.utils import timezone

from . import authz, limits, security_audit, step_up
from .api import Result, operation
from .errors import conflict, invalid, not_found
from .models import AdvertisingGrant
from .present import grant_view, page
from .validation import PAGE, choice, code_text, instant, page_params, parse, uuid_text

KINDS = tuple(AdvertisingGrant.Kind.values)
REGISTRATION = AdvertisingGrant.Kind.ADVERTISER_REGISTRATION
REVOKED_REASON = "administrator_revoked"
EXPIRED_REASON = "expired_replaced"


def _revoke(grant, actor_id, reason):
    grant.state, grant.revoked_at, grant.revoked_by_account_id = AdvertisingGrant.State.REVOKED, timezone.now(), actor_id
    grant.revoked_reason_code = reason
    grant.version += 1
    grant.save(update_fields=["state", "revoked_at", "revoked_by_account_id", "revoked_reason_code", "version"])


@operation("grant_list", roles=authz.ADMINISTRATOR, mfa=True, budget="admin")
def grant_list(ctx, data):
    fields = parse(data, PAGE)
    step_up.require(ctx, "p2_get_admin_ad_grants", None, data)
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    query = AdvertisingGrant.objects.order_by("id")
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    rows = list(query[:limit + 1])
    with transaction.atomic():
        security_audit.record("advertising.grant_list_read", ctx.actor_id, "account", ctx.actor_id)
    return Result(200, page(rows, limit, grant_view))


@operation("grant_create", roles=authz.ADMINISTRATOR, mfa=True, idempotent=True, budget="admin")
def grant_create(ctx, data):
    fields = parse(data, {"account_id": (uuid_text, True), "grant": (choice(*KINDS), True),
                          "scope_id": (uuid_text, False), "expires_at": (instant, False),
                          "reason_code": (code_text, True)})
    step_up.require(ctx, "p2_post_admin_ad_grants", None, data)
    account, kind, scope = fields["account_id"], fields["grant"], fields.get("scope_id")
    if "expires_at" in fields and fields["expires_at"] <= timezone.now():
        raise invalid()
    if kind == REGISTRATION and scope is not None:
        raise invalid()  # the registration entitlement is not about an existing advertiser
    if account == ctx.actor_id:
        raise conflict("self_grant", "Administrators cannot grant to themselves")
    with transaction.atomic():
        if kind != REGISTRATION and authz.ever_member(account, scope):
            raise conflict("reviewer_conflict", "The account is or was a member of an advertiser in scope")
        active = AdvertisingGrant.objects.select_for_update().filter(account_id=account, grant=kind, scope_id=scope,
                                                                 state=AdvertisingGrant.State.ACTIVE).first()
        if active is not None:
            if not active.is_expired:
                raise conflict("grant_exists", "An active grant already exists")
            _revoke(active, ctx.actor_id, EXPIRED_REASON)
        grant = AdvertisingGrant.objects.create(account_id=account, grant=kind, scope_id=scope,
                                           expires_at=fields.get("expires_at"), reason_code=fields["reason_code"],
                                           requested_by_account_id=ctx.actor_id, approved_by_account_id=ctx.actor_id)
        security_audit.record("advertising.grant_created", ctx.actor_id, "account", account)
    return Result(202, grant_view(grant))



@operation("grant_revoke", roles=authz.ADMINISTRATOR, mfa=True, idempotent=True, budget="admin")
def grant_revoke(ctx, data):
    fields = parse(data, {"grant_id": (uuid_text, True)})
    step_up.require(ctx, "p2_delete_admin_ad_grants_id", fields["grant_id"], data)
    with transaction.atomic():
        grant = AdvertisingGrant.objects.select_for_update().filter(pk=fields["grant_id"]).first()
        if grant is None:
            raise not_found()
        if grant.state == AdvertisingGrant.State.ACTIVE:
            _revoke(grant, ctx.actor_id, REVOKED_REASON)
            security_audit.record("advertising.grant_revoked", ctx.actor_id, "account", grant.account_id)
    return Result(204, None)

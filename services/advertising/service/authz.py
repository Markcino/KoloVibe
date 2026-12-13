"""The ONE entitlement module. Other modules never query AdvertiserMembership or AdvertisingGrant directly.

Non-entitlement is always 404, identical to an unknown id, so object existence is never disclosed.
"""
from uuid import UUID

from django.db.models import Q
from django.utils import timezone

from .errors import not_found
from .models import AdvertisingGrant, Advertiser, AdvertiserMembership

OWNER = AdvertiserMembership.Role.OWNER
MANAGER = AdvertiserMembership.Role.MANAGER
ANALYST = AdvertiserMembership.Role.ANALYST
ANY = (OWNER, MANAGER, ANALYST)
OWNER_OR_MANAGER = (OWNER, MANAGER)
REGISTRATION = "advertiser_registration"
ACTIVE = AdvertiserMembership.State.ACTIVE

# Identity roles an operation may name. Moderators, administrators and reviewers can never hold a membership (AD-R-005).
CUSTOMER = ("viewer", "creator")
ADMINISTRATOR = ("administrator",)


def require_member(actor_id, advertiser_id, roles=ANY, *, lock=False):
    """Return (advertiser, membership) for an active membership with an allowed role, else 404."""
    query = AdvertiserMembership.objects.select_related("advertiser").filter(
        advertiser_id=advertiser_id, account_id=actor_id, state=ACTIVE, role__in=roles)
    if lock:
        query = query.select_for_update(of=("self",))
    membership = query.first()
    if membership is None:
        raise not_found()
    return membership.advertiser, membership


def gate(actor_id, data, roles=ANY):
    """Authorize before validating: a body naming an advertiser the actor is not entitled to is a 404.

    A body that names no well-formed advertiser id is left to normal validation (400): nothing is disclosed.
    """
    advertiser_id = data.get("advertiser_id") if isinstance(data, dict) else None
    try:
        parsed = UUID(advertiser_id)
    except (ValueError, TypeError, AttributeError):
        return
    if str(parsed) == advertiser_id:
        require_member(actor_id, advertiser_id, roles)


def lock_advertiser(advertiser_id):
    """Serialize membership changes on one advertiser (last-owner and team-size invariants). Call inside atomic()."""
    advertiser = Advertiser.objects.select_for_update().filter(pk=advertiser_id).first()
    if advertiser is None:
        raise not_found()
    return advertiser


def memberships_of(actor_id):
    return AdvertiserMembership.objects.select_related("advertiser").filter(account_id=actor_id, state=ACTIVE)


def advertisers_of(account_id):
    """Ids of the advertisers the account currently belongs to: delivery never serves an advertiser to its own team."""
    return AdvertiserMembership.objects.filter(account_id=account_id, state=ACTIVE).values_list("advertiser_id",
                                                                                                 flat=True)


def members_of(advertiser):
    return AdvertiserMembership.objects.filter(advertiser=advertiser, state=ACTIVE)


def is_member(actor_id, advertiser_id):
    return AdvertiserMembership.objects.filter(advertiser_id=advertiser_id, account_id=actor_id, state=ACTIVE).exists()


def ever_member(account_id, advertiser_id=None):
    """Current or past membership: a reviewer with either is conflicted for that advertiser (or, unscoped, for any)."""
    query = AdvertiserMembership.objects.filter(account_id=account_id)
    return (query.filter(advertiser_id=advertiser_id) if advertiser_id else query).exists()


def grant_membership(advertiser, account_id, role, granted_by):
    return AdvertiserMembership.objects.create(advertiser=advertiser, account_id=account_id, role=role,
                                              granted_by_account_id=granted_by)


def remove_membership(membership):
    membership.state = AdvertiserMembership.State.REMOVED
    membership.removed_at = timezone.now()
    membership.version += 1
    membership.save(update_fields=["state", "removed_at", "version"])


def active_grants(account_id, kind):
    now = timezone.now()
    return AdvertisingGrant.objects.filter(account_id=account_id, grant=kind, state=AdvertisingGrant.State.ACTIVE).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now))


def holds_reviewer_grant(account_id):
    """AD-R-005: an account with any active reviewer grant cannot become a member (registration is not a reviewer grant)."""
    now = timezone.now()
    return AdvertisingGrant.objects.filter(account_id=account_id, state=AdvertisingGrant.State.ACTIVE).exclude(
        grant=REGISTRATION).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now)).exists()


def has_grant(account_id, kind, scope_id=None):
    """An active, unexpired grant of `kind` covering `scope_id` (an unscoped grant covers every advertiser)."""
    return active_grants(account_id, kind).filter(Q(scope_id__isnull=True) | Q(scope_id=scope_id)).exists()


STAFF = ("moderator", "administrator")


def review_scope(account_id, kind):
    """(covers every advertiser, advertiser ids covered) for the account's active, unexpired grants of `kind`."""
    scopes = set(active_grants(account_id, kind).values_list("scope_id", flat=True))
    return None in scopes, scopes - {None}


def may_review(account_id, kind, advertiser_id, submitted_by=None):
    """A grant covering the advertiser, no current or past membership of it, and never one's own submission."""
    return (has_grant(account_id, kind, advertiser_id) and not ever_member(account_id, advertiser_id)
            and account_id != submitted_by)

"""The ONE entitlement module. Other modules never query OrganizerMembership or EventsGrant directly.

Non-entitlement is always 404, identical to an unknown id, so object existence is never disclosed.
"""
from uuid import UUID

from django.db.models import Q
from django.utils import timezone

from .errors import not_found
from .models import EventsGrant, Organizer, OrganizerMembership

OWNER = OrganizerMembership.Role.OWNER
MANAGER = OrganizerMembership.Role.MANAGER
CHECKIN = OrganizerMembership.Role.CHECKIN
ANY = (OWNER, MANAGER, CHECKIN)
OWNER_OR_MANAGER = (OWNER, MANAGER)
ACTIVE = OrganizerMembership.State.ACTIVE

# Identity roles an operation may name. Moderators and administrators can never hold a membership (EV-R-006).
CUSTOMER = ("viewer", "creator")
ADMINISTRATOR = ("administrator",)


def require_member(actor_id, organizer_id, roles=ANY, *, lock=False):
    """Return (organizer, membership) for an active membership with an allowed role, else 404."""
    query = OrganizerMembership.objects.select_related("organizer").filter(
        organizer_id=organizer_id, account_id=actor_id, state=ACTIVE, role__in=roles)
    if lock:
        query = query.select_for_update(of=("self",))
    membership = query.first()
    if membership is None:
        raise not_found()
    return membership.organizer, membership


def require_scanner(actor_id, event, *, lock=False):
    """The membership that may scan tickets for `event`, else 404 (DOC-205 checkin: owner or manager of the event's
    organizer, or a `checkin` member with an active assignment to this event; EV-R-072).

    With `lock`, the membership and assignment rows stay locked until the caller's transaction ends, so a removal
    that commits first refuses this scan, and a removal that comes later waits for the scan to finish."""
    from .models import CheckinAssignment
    query = OrganizerMembership.objects.filter(
        organizer_id=event.organizer_id, account_id=actor_id, state=ACTIVE, role__in=ANY)
    if lock:
        query = query.select_for_update(no_key=True)
    membership = query.first()
    if membership is None:
        raise not_found()
    if membership.role == CHECKIN:
        assignments = CheckinAssignment.objects.filter(event_id=event.id, membership=membership,
                                                       state=CheckinAssignment.State.ACTIVE)
        if lock:
            assignments = assignments.select_for_update(no_key=True)
        if assignments.first() is None:
            raise not_found()
    return membership


def checkin_member(organizer, account_id):
    """An active `checkin` member of the organizer, or None: only they are assigned to events."""
    return OrganizerMembership.objects.filter(organizer=organizer, account_id=account_id, state=ACTIVE,
                                              role=CHECKIN).first()


def gate(actor_id, data, roles=ANY):
    """Authorize before validating: a body naming an organizer the actor is not entitled to is a 404.

    A body that names no well-formed organizer id is left to normal validation (400): nothing is disclosed.
    """
    organizer_id = data.get("organizer_id") if isinstance(data, dict) else None
    try:
        parsed = UUID(organizer_id)
    except (ValueError, TypeError, AttributeError):
        return
    if str(parsed) == organizer_id:
        require_member(actor_id, organizer_id, roles)


def lock_organizer(organizer_id):
    """Serialize membership changes on one organizer (last-owner and team-size invariants). Call inside atomic()."""
    organizer = Organizer.objects.select_for_update().filter(pk=organizer_id).first()
    if organizer is None:
        raise not_found()
    return organizer


def memberships_of(actor_id):
    return OrganizerMembership.objects.select_related("organizer").filter(account_id=actor_id, state=ACTIVE)


def members_of(organizer):
    return OrganizerMembership.objects.filter(organizer=organizer, state=ACTIVE)


def is_member(actor_id, organizer_id):
    return OrganizerMembership.objects.filter(organizer_id=organizer_id, account_id=actor_id, state=ACTIVE).exists()


def ever_member(account_id, organizer_id=None):
    """Current or past membership: a reviewer with either is conflicted for that organizer (or, unscoped, for any)."""
    query = OrganizerMembership.objects.filter(account_id=account_id)
    return (query.filter(organizer_id=organizer_id) if organizer_id else query).exists()


def grant_membership(organizer, account_id, role, granted_by):
    return OrganizerMembership.objects.create(organizer=organizer, account_id=account_id, role=role,
                                              granted_by_account_id=granted_by)


def remove_membership(membership):
    membership.state = OrganizerMembership.State.REMOVED
    membership.removed_at = timezone.now()
    membership.version += 1
    membership.save(update_fields=["state", "removed_at", "version"])


def active_grants(account_id, kind):
    now = timezone.now()
    return EventsGrant.objects.filter(account_id=account_id, grant=kind, state=EventsGrant.State.ACTIVE).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now))


def has_grant(account_id, kind, scope_id=None):
    """An active, unexpired grant of `kind` covering `scope_id` (an unscoped grant covers every organizer)."""
    return active_grants(account_id, kind).filter(Q(scope_id__isnull=True) | Q(scope_id=scope_id)).exists()


STAFF = ("moderator", "administrator")


def review_scope(account_id, kind):
    """(covers every organizer, organizer ids covered) for the account's active, unexpired grants of `kind`."""
    scopes = set(active_grants(account_id, kind).values_list("scope_id", flat=True))
    return None in scopes, scopes - {None}


def may_review(account_id, kind, organizer_id, submitted_by=None):
    """A grant covering the organizer, no current or past membership of it, and never one's own submission."""
    return (has_grant(account_id, kind, organizer_id) and not ever_member(account_id, organizer_id)
            and account_id != submitted_by)

"""E2a: venues, event drafts and their revisions (DOC-205; DR-EV-14, 15, 16).

Owners and managers of an organizer manage its venues and draft events. An event's reviewable content lives in
revisions: a draft revision is edited in place until it is submitted, and a submitted revision is never edited. After
a reviewer requests changes or rejects a revision, the next edit starts a new draft revision. Submission, review,
publication and unpublishing are in publication.py.

Owner policy (DR-EV-15) comes from the reviewed policy file and fails closed: the county list, the time zones an event
may use and the maximum event length. Two structural rules need no policy: an event cannot start in the past, and it
must end after it starts.

Not accepted yet (recorded in the E2a results as contract gaps): `category_id`, because DOC-205 identifies a
category by `key`, not by a UUID; and `image_asset_id`, because Content does not yet confirm that an asset belongs to
the caller.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import authz, limits, policy, security_audit
from .api import Result, operation
from .errors import ApiError, conflict, invalid, not_found
from .models import Event, EventRevision, Organizer, Venue
from .validation import (
    PAGE,
    clean_text,
    code_text,
    instant,
    page_params,
    parse,
    uuid_text,
    version,
)

CUSTOMER, TEAM = authz.CUSTOMER, authz.OWNER_OR_MANAGER
ORGANIZER = {"organizer_id": (uuid_text, True)}
EDITABLE = (Event.State.DRAFT, Event.State.CHANGES_REQUESTED)
R = EventRevision.State
REVISABLE = (R.CHANGES_REQUESTED, R.REJECTED)  # a decided revision is kept; the next edit starts a new one
O = Organizer.State


def _county(value):
    value = code_text(value)
    if value not in policy.vocabulary("counties"):
        raise invalid()
    return value


VENUE = {"name": (lambda v: clean_text(v, 1, 200), True), "address": (lambda v: clean_text(v, 1, 500), True),
         "county": (_county, True), "city": (lambda v: clean_text(v, 0, 200), False)}


def _refused(value):
    raise ApiError(400, "This field is not accepted yet", "field_not_supported")


EVENT = {"title": (lambda v: clean_text(v, 1, 200), True),
         "description": (lambda v: clean_text(v, 0, 6000, multiline=True), False),
         "starts_at": (instant, True), "ends_at": (instant, True),
         "timezone": (lambda v: clean_text(v, 1, 64), True), "venue_id": (uuid_text, False),
         "category_id": (_refused, False), "image_asset_id": (_refused, False)}


def _writable(organizer):
    if organizer.state in (O.CLOSED, O.SUSPENDED):
        raise conflict("organizer_" + organizer.state, "The organizer's state does not allow this")


def _venue_view(venue):
    return {"id": str(venue.id), "organizer_id": str(venue.organizer_id), "name": venue.name,
            "address": venue.address, "county": venue.county, "version": venue.version}


def _venue_body(venue):
    body = {"name": venue.name, "address": venue.address, "county": venue.county}
    if venue.city:
        body["city"] = venue.city
    return body


def _latest(event):
    return event.revisions.order_by("-number").first()


def _event_view(event, revision=None):
    revision = revision or _latest(event)
    candidate = revision.candidate
    body = {"id": str(event.id), "state": event.state, "version": event.version, "title": candidate["title"],
            "description": candidate.get("description", ""), "starts_at": candidate["starts_at"],
            "ends_at": candidate["ends_at"], "timezone": candidate["timezone"], "revision_id": str(revision.id),
            "review_state": revision.state}
    if candidate.get("venue_id"):
        venue = Venue.objects.filter(pk=candidate["venue_id"], organizer_id=event.organizer_id).first()
        if venue is not None:
            body["venue"] = _venue_body(venue)
    return body


def _revision_view(revision, *, reviewer=False):
    """DOC-205 P2EventRevision. The team never learns which reviewer holds a claim: `claimed_by` is null for it."""
    claimed = revision.claimed_by_account_id if reviewer else None
    return {"id": str(revision.id), "event_id": str(revision.event_id), "revision": revision.number,
            "state": revision.state, "candidate": revision.candidate,
            "submitted_by": str(revision.submitted_by_account_id),
            "claimed_by": None if claimed is None else str(claimed), "version": revision.version}


def _candidate(organizer, fields):
    """Validate an event write against policy and structure; return the canonical candidate to store."""
    if fields["timezone"] not in policy.timezones():
        raise invalid()
    longest = timedelta(hours=policy.value("max_event_length_hours"))
    starts, ends = fields["starts_at"], fields["ends_at"]
    if starts <= timezone.now() or not starts < ends or ends - starts > longest:
        raise conflict("event_time_invalid", "The event must start in the future, end after it starts and fit the "
                                             "maximum length")
    candidate = {"title": fields["title"], "starts_at": starts.isoformat(), "ends_at": ends.isoformat(),
                 "timezone": fields["timezone"]}
    if fields.get("description"):
        candidate["description"] = fields["description"]
    if "venue_id" in fields:
        if not organizer.venues.filter(pk=fields["venue_id"]).exists():
            raise not_found()
        candidate["venue_id"] = str(fields["venue_id"])
    return candidate


def revalidate(organizer, candidate):
    """Check a stored candidate against today's policy and clock (submission and publication)."""
    fields = {**candidate, "starts_at": instant(candidate["starts_at"]), "ends_at": instant(candidate["ends_at"])}
    return _candidate(organizer, fields)


def _page(query, fields, view):
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    rows = list(query.order_by("id")[:limit + 1])
    return {"items": [view(row) for row in rows[:limit]],
            "next_cursor": str(rows[limit - 1].id) if len(rows) > limit else None}


# ---- venues ---------------------------------------------------------------------------------------------------------
@operation("venue_list", roles=CUSTOMER, budget="read", member_roles=TEAM)
def venue_list(ctx, data):
    fields = parse(data, {**ORGANIZER, **PAGE})
    organizer, _ = authz.require_member(ctx.actor_id, fields["organizer_id"], TEAM)
    return Result(200, _page(organizer.venues.all(), fields, _venue_view))


@operation("venue_create", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def venue_create(ctx, data):
    fields = parse(data, {**ORGANIZER, **VENUE})
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        authz.require_member(ctx.actor_id, organizer.id, TEAM)
        _writable(organizer)
        if organizer.venues.count() >= limits.MAX_VENUES_PER_ORGANIZER:
            raise conflict("venue_limit", "Venue limit reached")
        venue = Venue.objects.create(organizer=organizer, name=fields["name"], address=fields["address"],
                                     county=fields["county"], city=fields.get("city", ""))
        security_audit.record("events.venue_created", ctx.actor_id, "organizer", organizer.id)
    return Result(202, _venue_view(venue))


@operation("venue_update", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def venue_update(ctx, data):
    fields = parse(data, {**ORGANIZER, "venue_id": (uuid_text, True), "version": (version, False), **VENUE})
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        authz.require_member(ctx.actor_id, organizer.id, TEAM)
        _writable(organizer)
        venue = organizer.venues.select_for_update().filter(pk=fields["venue_id"]).first()
        if venue is None:
            raise not_found()
        if "version" in fields and fields["version"] != venue.version:
            raise conflict("stale_version", "The venue changed; reload and retry")
        venue.name, venue.address, venue.county = fields["name"], fields["address"], fields["county"]
        venue.city = fields.get("city", "")
        venue.version += 1
        venue.save(update_fields=["name", "address", "county", "city", "version"])
        security_audit.record("events.venue_updated", ctx.actor_id, "organizer", organizer.id)
    return Result(200, _venue_view(venue))


# ---- events ---------------------------------------------------------------------------------------------------------
def _event(organizer, event_id, *, lock=False):
    query = organizer.events.filter(pk=event_id)
    if lock:
        query = query.select_for_update()
    event = query.first()
    if event is None:
        raise not_found()
    return event


@operation("event_list", roles=CUSTOMER, budget="read", member_roles=TEAM)
def event_list(ctx, data):
    fields = parse(data, {**ORGANIZER, **PAGE})
    organizer, _ = authz.require_member(ctx.actor_id, fields["organizer_id"], TEAM)
    return Result(200, _page(organizer.events.all(), fields, _event_view))


@operation("event_create", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def event_create(ctx, data):
    fields = parse(data, {**ORGANIZER, **EVENT})
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        authz.require_member(ctx.actor_id, organizer.id, TEAM)
        _writable(organizer)
        candidate = _candidate(organizer, fields)
        if organizer.events.filter(state__in=EDITABLE).count() >= limits.MAX_DRAFT_EVENTS_PER_ORGANIZER:
            raise conflict("draft_limit", "Draft event limit reached")
        event = Event.objects.create(organizer=organizer, created_by_account_id=ctx.actor_id)
        revision = EventRevision.objects.create(event=event, number=1, candidate=candidate,
                                                submitted_by_account_id=ctx.actor_id)
        security_audit.record("events.event_created", ctx.actor_id, "organizer", organizer.id)
    return Result(202, _event_view(event, revision))


@operation("event_get", roles=CUSTOMER, budget="read", member_roles=TEAM)
def event_get(ctx, data):
    fields = parse(data, {**ORGANIZER, "event_id": (uuid_text, True)})
    organizer, _ = authz.require_member(ctx.actor_id, fields["organizer_id"], TEAM)
    return Result(200, _event_view(_event(organizer, fields["event_id"])))


@operation("event_update", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def event_update(ctx, data):
    """Edit the draft revision of a draft event, or start a new one after changes were requested or a rejection.

    Edits to an approved or published event (a new revision while the approved one stays public) are not built yet.
    """
    fields = parse(data, {**ORGANIZER, "event_id": (uuid_text, True), "version": (version, True), **EVENT})
    with transaction.atomic():
        organizer = authz.lock_organizer(fields["organizer_id"])
        authz.require_member(ctx.actor_id, organizer.id, TEAM)
        _writable(organizer)
        event = _event(organizer, fields["event_id"], lock=True)
        if event.version != fields["version"]:
            raise conflict("stale_version", "The event changed; reload and retry")
        revision = event.revisions.select_for_update().order_by("-number").first()
        if event.state not in EDITABLE or revision.state not in (R.DRAFT, *REVISABLE):
            raise conflict("state_conflict", "Only a draft can be edited")
        candidate = _candidate(organizer, fields)
        if revision.state in REVISABLE:
            revision = EventRevision.objects.create(event=event, number=revision.number + 1, candidate=candidate,
                                                    submitted_by_account_id=ctx.actor_id)
        else:
            revision.candidate = candidate
            revision.version += 1
            revision.save(update_fields=["candidate", "version"])
        event.version += 1
        event.save(update_fields=["version"])
        security_audit.record("events.event_updated", ctx.actor_id, "organizer", organizer.id)
    return Result(200, _event_view(event, revision))


@operation("revision_list", roles=CUSTOMER, budget="read", member_roles=TEAM)
def revision_list(ctx, data):
    fields = parse(data, {**ORGANIZER, "event_id": (uuid_text, True), **PAGE})
    organizer, _ = authz.require_member(ctx.actor_id, fields["organizer_id"], TEAM)
    event = _event(organizer, fields["event_id"])
    return Result(200, _page(event.revisions.all(), fields, _revision_view))


@operation("revision_get", roles=CUSTOMER, budget="read", member_roles=TEAM)
def revision_get(ctx, data):
    fields = parse(data, {**ORGANIZER, "event_id": (uuid_text, True), "revision_id": (uuid_text, True)})
    organizer, _ = authz.require_member(ctx.actor_id, fields["organizer_id"], TEAM)
    revision = _event(organizer, fields["event_id"]).revisions.filter(pk=fields["revision_id"]).first()
    if revision is None:
        raise not_found()
    return Result(200, _revision_view(revision))

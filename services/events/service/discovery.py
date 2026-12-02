"""E3a: public event discovery (DOC-205 p2_get_events, p2_get_events_event, p2_get_event_categories; EV-R-020).

Public reads come only from `EventListing`, a projection written when an event is published and removed when it
stops being published (unpublish, suspension, cancellation). A listing is shown only while its organizer is
verified, so suspending or restricting an organizer hides its events at once without touching them. The projection
carries the approved revision's allowlisted fields and a venue snapshot taken at publication: a later venue edit
does not reach the public until the event is published again. No account, reviewer, organizer or inventory
identifier is ever returned.

Anyone may read, signed in or not. Reads are throttled per account, or per client address for anonymous callers.

Owner policy (DR-EV-15) fails closed: the public category list (`event_categories`) and the maximum date window a
search may cover (`max_discovery_window_days`). Filtering by category is refused until events carry a category
(contract gap C-1 in the E2a results).
"""
import base64
import hashlib
import hmac
import json
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from . import limits, policy
from .api import ANONYMOUS, Result, operation
from .drafts import _latest, _venue_body
from .errors import ApiError, invalid, not_found
from .models import Event, EventListing, Organizer, Venue
from .validation import clean_text, code_text, instant, parse, uuid_text

PUBLIC = (ANONYMOUS, "viewer", "creator", "moderator", "administrator")


def _cursor(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 512:
        raise invalid()
    return value


CURSOR = (_cursor, False)


def _limit(value):
    if isinstance(value, str) and value.isdigit() and len(value) <= 3:
        value = int(value)
    if type(value) is not int or not 1 <= value <= limits.PAGE_SIZE:
        raise invalid()
    return value


def _refused(value):
    raise ApiError(400, "This filter is not accepted yet", "field_not_supported")


SEARCH = {"q": (lambda v: clean_text(v, 1, 200), False), "category": (_refused, False), "county": (code_text, False),
          "from": (instant, False), "to": (instant, False), "cursor": CURSOR, "limit": (_limit, False)}


# ---- projection -----------------------------------------------------------------------------------------------------
def refresh(event, revision=None):
    """Write or remove the public listing so that it exists exactly while the event is published."""
    if event.state != Event.State.PUBLISHED:
        EventListing.objects.filter(event=event).delete()
        return
    revision = revision or _latest(event)
    candidate = revision.candidate
    venue = None
    if candidate.get("venue_id"):
        row = Venue.objects.filter(pk=candidate["venue_id"], organizer_id=event.organizer_id).first()
        venue = None if row is None else _venue_body(row)
    EventListing.objects.update_or_create(event=event, defaults={
        "organizer_id": event.organizer_id, "revision": revision, "title": candidate["title"],
        "description": candidate.get("description", ""), "starts_at": instant(candidate["starts_at"]),
        "ends_at": instant(candidate["ends_at"]), "timezone": candidate["timezone"], "venue": venue,
        "county": "" if venue is None else venue["county"], "version": event.version})


def _visible():
    return EventListing.objects.filter(organizer__state=Organizer.State.VERIFIED,
                                       event__state=Event.State.PUBLISHED)


def _view(listing):
    body = {"id": str(listing.event_id), "state": "published", "version": listing.version, "title": listing.title,
            "description": listing.description, "starts_at": listing.starts_at.isoformat(),
            "ends_at": listing.ends_at.isoformat(), "timezone": listing.timezone}
    if listing.venue is not None:
        body["venue"] = listing.venue
    return body


# ---- signed cursors -------------------------------------------------------------------------------------------------
def _mac(body):
    return hmac.new(settings.SECRET_KEY.encode(), ("events-cursor:" + body).encode(), hashlib.sha256).hexdigest()


def _sign(payload):
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{body}.{_mac(body)}"


def _unsign(cursor, keys):
    try:
        body, mac = cursor.split(".")
        if not hmac.compare_digest(mac, _mac(body)):
            raise ValueError
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if not isinstance(payload, dict) or set(payload) != keys:
            raise ValueError
        return payload
    except (ValueError, TypeError, UnicodeError):
        raise invalid() from None


# ---- operations -----------------------------------------------------------------------------------------------------
@operation("public_event_list", roles=PUBLIC, budget="public_read")
def public_event_list(ctx, data):
    """Published events that have not ended, starting inside the window, soonest first."""
    fields = parse(data, SEARCH)
    limit = fields.get("limit", limits.PAGE_SIZE)
    window = timedelta(days=policy.value("max_discovery_window_days"))
    now = timezone.now()
    start = fields.get("from", now)
    end = fields.get("to", start + window)
    if end < start or end - start > window:
        raise ApiError(400, "The date range is invalid or wider than allowed", "date_range_invalid")
    filters = {"q": fields.get("q"), "county": fields.get("county"),
               "from": fields["from"].isoformat() if "from" in fields else None,
               "to": fields["to"].isoformat() if "to" in fields else None}
    digest = hashlib.sha256(json.dumps(filters, sort_keys=True).encode()).hexdigest()
    # Not ended, and overlapping [start, end]: an event already under way still shows.
    query = _visible().filter(ends_at__gt=max(now, start), starts_at__lte=end)
    if fields.get("county"):
        query = query.filter(county=fields["county"])
    if fields.get("q"):
        query = query.filter(Q(title__icontains=fields["q"]) | Q(description__icontains=fields["q"]))
    if "cursor" in fields:
        position = _unsign(fields["cursor"], {"f", "s", "i"})
        if position["f"] != digest:
            raise invalid()
        after = instant(position["s"])
        query = query.filter(Q(starts_at__gt=after) | Q(starts_at=after, event_id__gt=uuid_text(position["i"])))
    rows = list(query.order_by("starts_at", "event_id")[:limit + 1])
    cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        cursor = _sign({"f": digest, "s": last.starts_at.isoformat(), "i": str(last.event_id)})
    return Result(200, {"items": [_view(row) for row in rows[:limit]], "next_cursor": cursor})


@operation("public_event_get", roles=PUBLIC, budget="public_read")
def public_event_get(ctx, data):
    fields = parse(data, {"event_id": (uuid_text, True)})
    listing = _visible().filter(event_id=fields["event_id"]).first()
    if listing is None:
        raise not_found()
    return Result(200, _view(listing))


@operation("event_category_list", roles=PUBLIC, budget="public_read")
def event_category_list(ctx, data):
    """The reviewed category list in policy order. The cursor is the last key returned, signed."""
    fields = parse(data, {"cursor": CURSOR, "limit": (_limit, False)})
    categories = policy.categories()
    limit = fields.get("limit", limits.PAGE_SIZE)
    start = 0
    if "cursor" in fields:
        keys = [item["key"] for item in categories]
        last = _unsign(fields["cursor"], {"k"})["k"]
        if last not in keys:
            raise invalid()
        start = keys.index(last) + 1
    page = categories[start:start + limit]
    more = start + limit < len(categories)
    return Result(200, {"items": page, "next_cursor": _sign({"k": page[-1]["key"]}) if more and page else None})

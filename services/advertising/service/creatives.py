"""AD E3: creatives and their immutable versions, team side (AD-R-020, 021, 023 to 025; DR-AD-24 to 27).

A creative belongs to one campaign; its content lives only in versions. A version is written once: a change is a
new version, and a submitted version is never edited. A draft that is replaced by a newer draft is `superseded`, as is
an approved version once a newer one is approved (review.py), so an edit never changes what was reviewed.

Format (DR-AD-26): a text-only native card, a headline and an optional body, plain text only. Owner and manager write;
every member reads. Images wait for the Content-owned shared image pipeline (DEC-P2-02, GD-05; its `ad_creative`
purpose is planned and disabled), so `asset_id` is refused with `field_not_supported` until Content can confirm the
asset belongs to the advertiser. Advertising builds no image handling of its own.

Disclosure: the "Sponsored" label and the advertiser's name are applied by the server at delivery (A4), never taken
from the creative. Creative text may not use any term the owner reserves (DR-AD-62), so it cannot imitate the label,
and it cannot carry markup.
"""
import unicodedata

from django.db import transaction
from django.utils import timezone

from . import authz, destinations, limits, policy, security_audit
from .api import Result, operation
from .campaigns import CAMPAIGN, find, verified
from .errors import ApiError, conflict, invalid, not_found
from .models import Campaign, Creative, CreativeVersion
from .present import page
from .validation import PAGE, clean_text, code_text, page_params, parse, uuid_text, version

CUSTOMER, TEAM = authz.CUSTOMER, authz.OWNER_OR_MANAGER
S, V = Campaign.State, CreativeVersion.State
CREATIVE = {**CAMPAIGN, "creative_id": (uuid_text, True)}
VERSION = {**CREATIVE, "version_id": (uuid_text, True)}
# A campaign that may still gain or change creatives (an approved one keeps its approved version while a new one is
# reviewed); cancelled, rejected, completed and suspended campaigns may not.
CREATIVE_OPEN = (S.DRAFT, S.IN_REVIEW, S.APPROVED, S.SCHEDULED, S.ACTIVE, S.PAUSED)
MARKUP = set("<>")


def _refused(value):
    raise ApiError(400, "This field is not accepted yet", "field_not_supported")


CONTENT = {"headline": (lambda v: v, True), "body": (lambda v: v, False), "asset_id": (_refused, False),
           "destination": (lambda v: v, True)}


def _words(text):
    folded = unicodedata.normalize("NFKC", text).casefold()
    return set("".join(char if char.isalnum() else " " for char in folded).split())


def _text(value, limit_name, *, multiline):
    text = clean_text(value, 0 if multiline else 1, policy.value(limit_name), multiline=multiline)
    if MARKUP & set(text):
        raise invalid()
    if _words(text) & policy.vocabulary("creative_reserved_terms"):
        raise conflict("reserved_term", "Creative text cannot use a reserved term such as the sponsored label")
    return text


def content(fields):
    """Validate creative content against today's policy and flags; return the model fields to store."""
    kind, ref, host = destinations.destination(fields["destination"])
    return {"headline": _text(fields["headline"], "creative_headline_max_length", multiline=False),
            "body": _text(fields.get("body", ""), "creative_body_max_length", multiline=True),
            "destination_kind": kind, "destination_ref": ref, "destination_host": host}


def recheck(version_row):
    """Check a stored version against today's policy and flags before review (submission and approval)."""
    content({"headline": version_row.headline, "body": version_row.body,
             "destination": {"kind": version_row.destination_kind, "ref": version_row.destination_ref}})


def review_state(row):
    if row.state == V.DRAFT:
        return "not_submitted"
    if row.state == V.SUBMITTED and row.claimed_by_account_id is not None:
        return "claimed"
    return row.state


def version_view(row, *, creative_id=None):
    """DOC-205 P2CreativeView. `id` is the version's id, or the creative's for the creative-level reads (AD-G-4)."""
    body = {"id": str(creative_id or row.id), "state": row.state, "version": row.version, "headline": row.headline,
            "destination": {"kind": row.destination_kind, "ref": row.destination_ref},
            "review_state": review_state(row)}
    if row.body:
        body["body"] = row.body
    if row.reason_code:
        body["reason_code"] = row.reason_code
    return body


def latest(creative, *, lock=False):
    query = creative.versions.order_by("-number")
    if lock:
        query = query.select_for_update()
    return query.first()


def _creative(campaign, creative_id, *, lock=False):
    query = campaign.creatives.filter(pk=creative_id)
    if lock:
        query = query.select_for_update()
    creative = query.first()
    if creative is None:
        raise not_found()
    return creative


def _open(campaign):
    if campaign.state not in CREATIVE_OPEN:
        raise conflict("state_conflict", "The campaign's state does not allow creative changes")


def _locked(ctx, fields):
    """Lock advertiser, campaign and creative in the order every Advertising write uses."""
    advertiser = authz.lock_advertiser(fields["advertiser_id"])
    authz.require_member(ctx.actor_id, advertiser.id, TEAM)
    verified(advertiser)
    campaign = find(advertiser, fields["campaign_id"], lock=True)
    _open(campaign)
    return advertiser, campaign


# ---- reads ----------------------------------------------------------------------------------------------------------
@operation("creative_get", roles=CUSTOMER, budget="read", member_roles=authz.ANY)
def creative_get(ctx, data):
    fields = parse(data, CREATIVE)
    advertiser, _ = authz.require_member(ctx.actor_id, fields["advertiser_id"], authz.ANY)
    creative = _creative(find(advertiser, fields["campaign_id"]), fields["creative_id"])
    return Result(200, version_view(latest(creative), creative_id=creative.id))


@operation("creative_version_list", roles=CUSTOMER, budget="read", member_roles=authz.ANY)
def creative_version_list(ctx, data):
    fields = parse(data, {**CREATIVE, **PAGE})
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    advertiser, _ = authz.require_member(ctx.actor_id, fields["advertiser_id"], authz.ANY)
    creative = _creative(find(advertiser, fields["campaign_id"]), fields["creative_id"])
    query = creative.versions.order_by("id")
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    return Result(200, page(list(query[:limit + 1]), limit, version_view))


# ---- team commands --------------------------------------------------------------------------------------------------
@operation("creative_create", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def creative_create(ctx, data):
    """A new creative with its first version as a draft."""
    fields = parse(data, {**CAMPAIGN, **CONTENT})
    values = content(fields)
    with transaction.atomic():
        advertiser, campaign = _locked(ctx, fields)
        if campaign.creatives.count() >= limits.MAX_CREATIVES_PER_CAMPAIGN:
            raise conflict("creative_limit", "Creative limit reached")
        creative = Creative.objects.create(campaign=campaign, created_by_account_id=ctx.actor_id)
        row = CreativeVersion.objects.create(creative=creative, number=1, created_by_account_id=ctx.actor_id,
                                             **values)
        security_audit.record("advertising.creative_created", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, version_view(row, creative_id=creative.id))


@operation("creative_version_create", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def creative_version_create(ctx, data):
    """A new draft version. An unsubmitted draft it replaces is superseded; a version in review must be decided first."""
    fields = parse(data, {**CREATIVE, **CONTENT})
    values = content(fields)
    with transaction.atomic():
        advertiser, campaign = _locked(ctx, fields)
        creative = _creative(campaign, fields["creative_id"], lock=True)
        previous = latest(creative, lock=True)
        if previous.state == V.SUBMITTED:
            raise conflict("version_in_review", "A version of this creative is in review")
        if previous.number >= limits.MAX_VERSIONS_PER_CREATIVE:
            raise conflict("version_limit", "Version limit reached")
        if previous.state == V.DRAFT:
            previous.state = V.SUPERSEDED
            previous.version += 1
            previous.save(update_fields=["state", "version"])
        row = CreativeVersion.objects.create(creative=creative, number=previous.number + 1,
                                             created_by_account_id=ctx.actor_id, **values)
        security_audit.record("advertising.creative_version_created", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, version_view(row))


@operation("creative_version_submit", roles=CUSTOMER, idempotent=True, budget="edit", member_roles=TEAM)
def creative_version_submit(ctx, data):
    fields = parse(data, {**VERSION, "version": (version, True), "reason_code": (code_text, False)})
    with transaction.atomic():
        advertiser, campaign = _locked(ctx, fields)
        creative = _creative(campaign, fields["creative_id"], lock=True)
        row = creative.versions.select_for_update().filter(pk=fields["version_id"]).first()
        if row is None:
            raise not_found()
        if row.version != fields["version"]:
            raise conflict("stale_version", "The version changed; reload and retry")
        if row.state != V.DRAFT or latest(creative).pk != row.pk:
            raise conflict("state_conflict", "Only the latest draft version can be submitted")
        recheck(row)
        row.state, row.submitted_by_account_id, row.submitted_at = V.SUBMITTED, ctx.actor_id, timezone.now()
        row.version += 1
        row.save(update_fields=["state", "submitted_by_account_id", "submitted_at", "version"])
        security_audit.record("advertising.creative_submitted", ctx.actor_id, "advertiser", advertiser.id)
    return Result(202, version_view(row))


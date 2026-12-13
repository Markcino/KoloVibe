"""A4: choose zero or one sponsored item for a feed or Explore slot (DEC-P2-27 O4 and O5; DR-AD-30 to 35, 40).

`ad_decision` answers 202 with one sponsored item, or 204 with nothing: the slot collapses (DR-AD-35: no gap, no
placeholder, never unreviewed content). Every reason for "nothing" gives the same 204, so a client cannot probe why.

Order of the checks, each failing closed to 204:

1. LIVE_DELIVERY is a closed constant (flags.py): while it is closed every request collapses and nothing is stored.
2. Consent: Identity must say the account opted in to `ads_delivery` (consent.py). Off by default; none is wired yet.
3. Placement and density: the placement must be one of the O4 native placements in the policy file; the slot must
   follow at least `first_ad_after_organic_items` organic items and at most one item in `max_one_ad_per_items` may be
   sponsored, so at least that many minus one organic items separate two sponsored ones. The feed belongs to other
   services, so the client states the slot's position; a client that lies only bounds itself, and the caps below
   still hold server-side.
4. Eligibility: campaign `active` and inside its schedule, for this placement; advertiser verified; an approved
   creative version; the viewer is not a member of the advertiser (no self-serving).
5. Frequency caps per campaign per account: `per_campaign_per_account_daily_cap` decisions in the last 24 hours and
   `per_campaign_per_account_weekly_cap` in the last 7 days. The campaign row is locked while counting, so two
   concurrent requests cannot both pass a cap.
6. Selection is contextual only (DR-AD-32): the placement is the only targeting input. No advertising ID, device,
   location, watch history, Points or Engagement data is read or stored. Among eligible campaigns the one with the
   fewest decisions in the last 24 hours goes first (pacing), ties by campaign id. No bidding, no paid priority.

The answer carries no price, campaign id or destination (AD-API A4). Spend and budget are not touched here (A7).
"""
import hashlib
import hmac
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from . import authz, consent, flags, policy
from .api import Result, operation
from .errors import invalid, not_found
from .models import AdDecision, Advertiser, Campaign, CreativeVersion
from .validation import parse, uuid_text

FORMATS = ("image", "video", "native")  # DOC-205 P2AdRequest.format; O4 allows native cards only
MAX_POSITION = 100_000
COLLAPSE = Result(204, None)
LABEL = "Sponsored"


def _position(value):
    if type(value) is not int or not 0 <= value <= MAX_POSITION:
        raise invalid()
    return value


def _optional_position(value):
    return None if value is None else _position(value)


def _consent_version(value):
    if type(value) is not int or not 1 <= value <= 2_147_483_647:
        raise invalid()
    return value


def _format(value):
    if value not in FORMATS:
        raise invalid()
    return value


FIELDS = {"placement_id": (uuid_text, True), "consent_version": (_consent_version, True), "format": (_format, True),
          "context_video_id": (uuid_text, False), "organic_position": (_position, True),
          "organic_since_last_sponsored": (_optional_position, False)}


def mac(decision_id, account_id, expires_at):
    """Binds the decision to its account and expiry; a key derived for this purpose only."""
    key = hmac.new(settings.SECRET_KEY.encode(), b"kolovibe-ad-decision-mac-v1", hashlib.sha256).digest()
    message = "\0".join((str(decision_id), str(account_id), expires_at.isoformat())).encode()
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def mac_matches(decision, account_id, presented):
    return isinstance(presented, str) and hmac.compare_digest(
        mac(decision.id, account_id, decision.expires_at), presented)


def _density_allows(rules, position, since_last):
    if position < rules["first_ad_after_organic_items"]:
        return False
    return since_last is None or since_last >= rules["max_one_ad_per_items"] - 1


def _placement_key(rules, placement_id):
    for key, value in rules["placements"].items():
        if value == str(placement_id):
            return key
    raise not_found()  # not an approved delivery placement


def _approved_version(campaign):
    """The newest approved version of the campaign's oldest creative that has one: deterministic, reviewed only."""
    return (CreativeVersion.objects.filter(creative__campaign=campaign, state=CreativeVersion.State.APPROVED)
            .order_by("creative__created_at", "creative_id", "-number").first())


def _candidates(placement_id, account_id, now):
    member_of = authz.advertisers_of(account_id)
    day = now - timedelta(days=1)
    return list(Campaign.objects.filter(
        state=Campaign.State.ACTIVE, placement_id=placement_id, starts_at__lte=now, ends_at__gt=now,
        advertiser__state=Advertiser.State.VERIFIED,
        creatives__versions__state=CreativeVersion.State.APPROVED,
    ).exclude(advertiser_id__in=member_of).distinct().annotate(
        recent=Count("decisions_issued", filter=Q(decisions_issued__issued_at__gt=day), distinct=True),
    ).order_by("recent", "id").values_list("id", flat=True))


def _under_caps(rules, campaign, account_id, now):
    issued = AdDecision.objects.filter(campaign=campaign, account_id=account_id)
    if issued.filter(issued_at__gt=now - timedelta(days=1)).count() >= rules["per_campaign_per_account_daily_cap"]:
        return False
    return issued.filter(issued_at__gt=now - timedelta(days=7)).count() < rules["per_campaign_per_account_weekly_cap"]


def decision_view(decision, account_id):
    version = decision.creative_version
    body = {"decision_id": str(decision.id), "mac": mac(decision.id, account_id, decision.expires_at),
            "expires_at": decision.expires_at.isoformat(), "advertiser_name": decision.campaign.advertiser.display_name,
            "headline": version.headline, "label": LABEL}
    if version.body:
        body["body"] = version.body
    return body


def choose(account_id, fields, now=None):
    """The selection itself, after the flag. Returns an AdDecision or None (collapse)."""
    if not consent.granted(account_id, consent.DELIVERY, fields["consent_version"]):
        return None
    rules = policy.delivery()
    key = _placement_key(rules, fields["placement_id"])
    if fields["format"] != "native":
        return None
    if not _density_allows(rules, fields["organic_position"], fields.get("organic_since_last_sponsored")):
        return None
    now = now or timezone.now()
    ttl = timedelta(seconds=rules["decision_ttl_seconds"])
    for campaign_id in _candidates(fields["placement_id"], account_id, now):
        with transaction.atomic():
            campaign = (Campaign.objects.select_for_update(of=("self",)).select_related("advertiser")
                        .filter(pk=campaign_id, state=Campaign.State.ACTIVE).first())
            if campaign is None or campaign.advertiser.state != Advertiser.State.VERIFIED:
                continue
            if not _under_caps(rules, campaign, account_id, now):
                continue
            version = _approved_version(campaign)
            if version is None:
                continue
            return AdDecision.objects.create(account_id=account_id, campaign=campaign, creative_version=version,
                                             placement_id=fields["placement_id"], placement_key=key,
                                             issued_at=now, expires_at=now + ttl)
    return None


@operation("ad_decision", roles=authz.CUSTOMER, verified_email=True, idempotent=True, budget="ad_decision")
def ad_decision(ctx, data):
    fields = parse(data, FIELDS)
    if not flags.LIVE_DELIVERY:
        return COLLAPSE
    decision = choose(ctx.actor_id, fields)
    if decision is None:
        return COLLAPSE
    return Result(202, decision_view(decision, ctx.actor_id))

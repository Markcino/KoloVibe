"""A5: impression and click reports against server-issued decisions (DEC-P2-27 O4 and O5; DR-AD-33, DR-AD-34).

A report is a claim, never a trusted event (AD-Policies 3). The server checks it and records one of the O4
outcomes: `valid`, `invalid` or `held`. Only `valid` can become billable, after the 24-hour hold (A7). Invalid
traffic gives holds, exclusions and alerts (FraudSignal plus a log line with ids only), and never an automatic
penalty on any account.

`ad_impression` always answers 204 with no body, so a client cannot probe the rules. A report changes nothing and is
only counted (AdEventRejection) when any of these is true:
- LIVE_DELIVERY is closed;
- the decision is unknown, belongs to another account or carries a wrong MAC;
- there is no `ads_measurement` consent;
- the decision has expired;
- the report repeats one already recorded.

Otherwise one AdEvent is stored, so a second report is a duplicate:
- `invalid`: `visible_ms` is under the viewability time (50% of the card visible for 1 continuous second; the client
  measures the 50% and reports the continuous time), or less time passed on the server between the decision and the
  report than that, or the viewer is a member of the advertiser (also an alert), or the account is over its hourly
  rate (also an alert);
- `held`: the DR-AD-34 rate thresholds (DEC-P2-30 P2) are not configured in the policy file (fails closed);
- `valid` otherwise.

`ad_click` needs a `valid` impression of the same decision, and at least `click_min_dwell_ms` between the impression
and the click on the server clock; otherwise it is `invalid`. The answer is the same for every outcome. It holds the
in-app destination resolved from the stored creative version; the client never supplies a URL. A repeat click
returns the same destination and records nothing new. Without `ads_measurement` consent the destination is still
returned, because following an ad is not measurement, but nothing is recorded.
"""
import logging
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from . import authz, consent, delivery, flags, policy
from .api import Result, operation
from .errors import invalid, not_found
from .models import AdDecision, AdEvent, AdEventRejection, FraudSignal
from .validation import parse, uuid_text

logger = logging.getLogger(__name__)
IMPRESSION, CLICK = "impression", "click"
VALID, INVALID, HELD = "valid", "invalid", "held"
NOTHING = Result(204, None)
MAX_VISIBLE_MS = 24 * 3600 * 1000


def _mac(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 256:
        raise invalid()
    return value


def _visible(value):
    if type(value) is not int or not 0 <= value <= MAX_VISIBLE_MS:
        raise invalid()
    return value


IMPRESSION_FIELDS = {"decision_id": (uuid_text, True), "mac": (_mac, True), "visible_ms": (_visible, True)}
CLICK_FIELDS = {"decision_id": (uuid_text, True), "mac": (_mac, True)}


def reject(kind, reason, now):
    """Count a report that changed nothing. Its own savepoint, so a counter race never undoes the caller's work."""
    try:
        with transaction.atomic():
            row, _ = AdEventRejection.objects.get_or_create(day=now.date(), kind=kind, reason=reason)
            AdEventRejection.objects.filter(pk=row.pk).update(count=F("count") + 1)
    except IntegrityError:
        AdEventRejection.objects.filter(day=now.date(), kind=kind, reason=reason).update(count=F("count") + 1)


def _decision(ctx, fields, kind, now):
    """The caller's own decision, locked, or None (counted). Unknown, foreign and wrong-MAC look the same."""
    decision = (AdDecision.objects.select_for_update(of=("self",)).select_related("campaign", "creative_version")
                .filter(pk=fields["decision_id"]).first())
    if decision is None or decision.account_id != ctx.actor_id or not delivery.mac_matches(decision, ctx.actor_id,
                                                                                    fields["mac"]):
        reject(kind, "unknown_decision", now)
        return None
    return decision


def _over_rate(account_id, kind, limit, now):
    return AdEvent.objects.filter(decision__account_id=account_id, kind=kind,
                                  received_at__gt=now - timedelta(hours=1)).count() >= limit


def _screen(decision, account_id, kind, now):
    """(outcome, reason, alert rule or None) for the account-level rules shared by impressions and clicks."""
    if authz.is_member(account_id, decision.campaign.advertiser_id):
        return INVALID, "self_interaction", "self_interaction"
    thresholds = policy.invalid_traffic()
    if thresholds is None:
        return HELD, "thresholds_unavailable", None
    limit = thresholds["max_impressions_per_account_hour" if kind == IMPRESSION else "max_clicks_per_account_hour"]
    if _over_rate(account_id, kind, limit, now):
        return INVALID, "excess_rate", "excess_rate"
    return VALID, "accepted", None


def _record(decision, kind, outcome, reason, alert, now, visible_ms=None):
    hold_until = now + timedelta(hours=policy.delivery()["billable_hold_hours"]) if outcome == VALID else None
    event = AdEvent.objects.create(decision=decision, kind=kind, received_at=now, visible_ms=visible_ms,
                                   outcome=outcome, reason_code=reason, hold_until=hold_until)
    if alert is not None:
        FraudSignal.objects.create(campaign=decision.campaign, event=event, rule=alert, created_at=now)
        # Ids and codes only: no account, address, MAC or creative text in the log (AD-Policies 5 "Logs").
        logger.warning("advertising_invalid_traffic_alert rule=%s campaign=%s event=%s", alert,
                       decision.campaign_id, event.id)
    return event


def record_impression(ctx, fields, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        decision = _decision(ctx, fields, IMPRESSION, now)
        if decision is None:
            return None
        if not consent.granted(ctx.actor_id, consent.MEASUREMENT):
            reject(IMPRESSION, "no_consent", now)
            return None
        if now > decision.expires_at:
            reject(IMPRESSION, "expired", now)
            return None
        if AdEvent.objects.filter(decision=decision, kind=IMPRESSION).exists():
            reject(IMPRESSION, "duplicate", now)
            return None
        threshold = policy.delivery()["impression_visible_ms"]
        if fields["visible_ms"] < threshold:
            outcome, reason, alert = INVALID, "below_viewability", None
        elif now - decision.issued_at < timedelta(milliseconds=threshold):
            outcome, reason, alert = INVALID, "impossible_timing", None
        else:
            outcome, reason, alert = _screen(decision, ctx.actor_id, IMPRESSION, now)
        return _record(decision, IMPRESSION, outcome, reason, alert, now, visible_ms=fields["visible_ms"])


def destination_view(version):
    return {"kind": version.destination_kind, "ref": version.destination_ref}


def record_click(ctx, fields, now=None):
    """Returns the decision (None when it is not the caller's); records at most one click."""
    now = now or timezone.now()
    with transaction.atomic():
        decision = _decision(ctx, fields, CLICK, now)
        if decision is None:
            return None
        if not consent.granted(ctx.actor_id, consent.MEASUREMENT):
            reject(CLICK, "no_consent", now)
            return decision
        if AdEvent.objects.filter(decision=decision, kind=CLICK).exists():
            reject(CLICK, "duplicate", now)
            return decision
        impression = AdEvent.objects.filter(decision=decision, kind=IMPRESSION, outcome=VALID).first()
        dwell = timedelta(milliseconds=policy.delivery()["click_min_dwell_ms"])
        if impression is None:
            outcome, reason, alert = INVALID, "click_without_impression", None
        elif now - impression.received_at < dwell:
            outcome, reason, alert = INVALID, "click_before_dwell", None
        else:
            outcome, reason, alert = _screen(decision, ctx.actor_id, CLICK, now)
        _record(decision, CLICK, outcome, reason, alert, now)
        return decision


@operation("ad_impression", roles=authz.CUSTOMER, verified_email=True, idempotent=True, budget="ad_signal")
def ad_impression(ctx, data):
    fields = parse(data, IMPRESSION_FIELDS)
    if not flags.LIVE_DELIVERY:
        return NOTHING
    record_impression(ctx, fields)
    return NOTHING


@operation("ad_click", roles=authz.CUSTOMER, verified_email=True, idempotent=True, budget="ad_signal")
def ad_click(ctx, data):
    fields = parse(data, CLICK_FIELDS)
    if not flags.LIVE_DELIVERY:
        raise not_found()  # no decision can exist while delivery is closed
    decision = record_click(ctx, fields)
    if decision is None:
        raise not_found()
    return Result(202, {"decision_id": str(decision.id), "accepted": True,
                        "destination": destination_view(decision.creative_version)})

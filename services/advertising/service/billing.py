"""A7 sandbox billing facts (DEC-P2-30 P3): staff-set CPM rates and sandbox invoice lines. No money moves here.

Pricing is CPM on valid impressions. Staff set the rate per campaign as an integer number of micro-minor units
(10^-6 of the campaign currency's minor unit) per impression, so a CPM of C minor units is a rate of C * 1000
micro-minor per impression. Rates are append-only (CampaignRate): the rate in effect for an impression is the latest
one set at or before the impression was received. An impression received while no rate was in effect is never counted.

An invoice line counts the `valid` impressions of one campaign at one rate whose billable hold (DEC-P2-27 O4
billable_hold_hours) has ended and that no earlier line counted. Its exact amount is impressions x rate in micro-minor
units, rounded half-up to minor units once, on the line, never per impression. `invalid` and `held` events never count:
invalid traffic (DR-AD-34, DEC-P2-30 P2) is excluded from billing and left for staff review.

What this module does not do:
- It charges, collects, reserves or debits nothing: no budget is consumed and the PAID_DELIVERY and PAYMENT_CHANNELS
  flags stay closed. Every line is in the `sandbox` book (a database constraint).
- It publishes no event. `kolovibe.advertising.invoice.issued.v1` makes Finance create a revenue record, and that
  record has no sandbox book; issuing invoices is not approved (DEC-P2-30 "sandbox invoices only"). The lines stay
  in Advertising until a reviewed decision wires an issued-invoice fact into a separate Finance sandbox book.
- Setting a rate is a staff operation with MFA, verified email and step-up. The Gateway routes it behind the closed
  advertising_admin flag (audit BE-03) and attests its proof (audit BE-04); it charges nothing. Computing lines is the
  `compute_sandbox_invoice_lines` job.
"""
from django.db import transaction
from django.utils import timezone

from . import authz, policy, security_audit, step_up
from .api import Result, operation
from .errors import ApiError, conflict, invalid, not_found
from .models import MAX_LINE_IMPRESSIONS, MAX_RATE_MICRO_MINOR, AdEvent, AdInvoiceLine, Campaign, CampaignRate
from .validation import parse, uuid_text, version

MICRO = 1_000_000
SANDBOX = "sandbox"
CLOSED_STATES = (Campaign.State.CANCELLED, Campaign.State.REJECTED, Campaign.State.COMPLETED)


def _rate(value):
    if type(value) is not int or not 1 <= value <= MAX_RATE_MICRO_MINOR:
        raise invalid()
    return value


RATE_FIELDS = {"campaign_id": (uuid_text, True), "version": (version, True),
               "micro_minor_per_impression": (_rate, True)}


def half_up_minor(amount_micro_minor):
    """Micro-minor to minor units, half-up, for a non-negative integer amount (DEC-P2-30 P3)."""
    if type(amount_micro_minor) is not int or amount_micro_minor < 0:
        raise ValueError("amount must be a non-negative integer")
    return (amount_micro_minor + MICRO // 2) // MICRO


def _authorized(ctx, advertiser_id):
    """An administrator, or a moderator with an `ad_billing` grant covering the advertiser; never a past or current
    member of it (no one prices their own campaign)."""
    if ctx.role != "administrator" and not authz.has_grant(ctx.actor_id, "ad_billing", advertiser_id):
        raise ApiError(403, "An advertising billing grant is required", "billing_grant_required")
    if authz.ever_member(ctx.actor_id, advertiser_id):
        raise conflict("reviewer_conflict", "You are or were a member of this advertiser")


def authorize(ctx, data):
    """Re-run campaign scope and staff privilege before the idempotency lookup and replay."""
    try:
        campaign_id = uuid_text(data.get("campaign_id"))
    except (TypeError, ValueError):
        return
    advertiser_id = Campaign.objects.filter(pk=campaign_id).values_list("advertiser_id", flat=True).first()
    if advertiser_id is None:
        raise not_found()
    _authorized(ctx, advertiser_id)


def rate_view(rate):
    return {"rate_id": str(rate.id), "campaign_id": str(rate.campaign_id), "currency": rate.currency,
            "micro_minor_per_impression": rate.micro_minor_per_impression, "set_at": rate.set_at.isoformat()}


@operation("campaign_rate_set", roles=authz.STAFF, mfa=True, verified_email=True, idempotent=True, budget="admin",
           authorize=authorize)
def campaign_rate_set(ctx, data):
    fields = parse(data, RATE_FIELDS)
    policy.pricing()  # the DEC-P2-30 P3 answers must be configured exactly, or 503
    step_up.require(ctx, "p2_post_admin_campaigns_id_rate", fields["campaign_id"], data)
    with transaction.atomic():
        found = Campaign.objects.filter(pk=fields["campaign_id"]).values_list("advertiser_id", flat=True).first()
        if found is None:
            raise not_found()
        advertiser = authz.lock_advertiser(found)
        campaign = Campaign.objects.select_for_update().get(pk=fields["campaign_id"])
        _authorized(ctx, advertiser.id)
        if campaign.version != fields["version"]:
            raise conflict("stale_version", "The campaign changed; reload and retry")
        if campaign.state in CLOSED_STATES:
            raise conflict("state_conflict", "The campaign's state does not allow a new rate")
        rate = CampaignRate.objects.create(campaign=campaign, currency=campaign.budget_currency,
                                           micro_minor_per_impression=fields["micro_minor_per_impression"],
                                           set_by_account_id=ctx.actor_id)
        security_audit.record("advertising.campaign_rate_set", ctx.actor_id, "advertiser", advertiser.id)
    return Result(201, rate_view(rate))


def _rate_for(rates, received_at):
    """The latest rate set at or before `received_at`, from rates ordered by set_at; None when none was in effect."""
    found = None
    for rate in rates:
        if rate.set_at > received_at:
            break
        found = rate
    return found


def _line(campaign, rate, event_ids, now, billable_before):
    count = len(event_ids)
    exact = count * rate.micro_minor_per_impression
    line = AdInvoiceLine.objects.create(campaign=campaign, rate=rate, book=SANDBOX, currency=rate.currency,
                                        micro_minor_per_impression=rate.micro_minor_per_impression,
                                        valid_impressions=count, amount_micro_minor=exact,
                                        amount_minor=half_up_minor(exact), billable_before=billable_before,
                                        computed_at=now)
    updated = AdEvent.objects.filter(pk__in=event_ids, invoice_line__isnull=True).update(invoice_line=line)
    if updated != count:  # the campaign lock makes this impossible; refuse rather than count twice
        raise RuntimeError("invoice line lost a race")
    return line


def compute_campaign_lines(campaign_id, now=None):
    """Sandbox invoice lines for one campaign's newly billable valid impressions, one per rate. Returns the lines."""
    policy.pricing()
    now = now or timezone.now()
    with transaction.atomic():
        campaign = Campaign.objects.select_for_update().filter(pk=campaign_id).first()
        if campaign is None:
            return []
        rates = list(CampaignRate.objects.filter(campaign=campaign).order_by("set_at", "id"))
        if not rates:
            return []
        events = (AdEvent.objects.filter(decision__campaign=campaign, kind="impression", outcome="valid",
                                         invoice_line__isnull=True, hold_until__lte=now,
                                         received_at__gte=rates[0].set_at)
                  .order_by("received_at", "id").values_list("id", "received_at"))
        groups = {}
        for event_id, received_at in events:
            rate = _rate_for(rates, received_at)
            if rate is not None:
                groups.setdefault(rate.id, (rate, []))[1].append(event_id)
        lines = []
        for rate, ids in groups.values():
            for start in range(0, len(ids), MAX_LINE_IMPRESSIONS):
                lines.append(_line(campaign, rate, ids[start:start + MAX_LINE_IMPRESSIONS], now, now))
        return lines


def compute_lines(now=None):
    """Every campaign with a rate: compute its sandbox lines. Safe to re-run; an impression is counted once."""
    policy.pricing()
    now = now or timezone.now()
    lines = []
    for campaign_id in CampaignRate.objects.values_list("campaign_id", flat=True).distinct().order_by("campaign_id"):
        lines += compute_campaign_lines(campaign_id, now)
    return lines


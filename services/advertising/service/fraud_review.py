"""Read-only staff queue of invalid-traffic signals (audit BE-26; AD-Policies 4; DOC-205 /admin/ad-fraud).

Moderator or administrator, MFA, verified email and an `ad_fraud` grant covering the campaign's advertiser
(DOC-205 grants_all ad_fraud). A reviewer without a covering grant, or a current or past member of the advertiser,
sees a 404 for a signal, exactly as for an unknown id, and the queue never lists it. Every queue and case read is
audited with ids only. Nothing here changes a signal, an event, a campaign or an account: claim and decision
(release or dismiss) are not built, so the queue lists open signals and every signal is shown at version 1 with no
claim. A signal is an alert, never a penalty (DEC-P2-27 O4 automatic_account_penalty false).
"""
from django.db import transaction

from . import authz, limits, security_audit
from .api import Result, operation
from .errors import ApiError, not_found
from .models import FraudSignal
from .present import page
from .validation import PAGE, page_params, parse, uuid_text

GRANT = "ad_fraud"
# FraudSignal state -> DOC-205 P2CaseView state. A released hold is the resolved outcome of a signal.
STATES = {FraudSignal.State.OPEN: "open", FraudSignal.State.RELEASED: "resolved",
          FraudSignal.State.DISMISSED: "dismissed"}


def signal_view(signal):
    """P2CaseView: ids and the rule code only; no viewer account, device or event detail leaves the service."""
    return {"id": str(signal.id), "subject_type": "campaign", "subject_id": str(signal.campaign_id),
            "state": STATES[signal.state], "reason_code": signal.rule, "version": 1, "claimed_by": None,
            "created_at": signal.created_at.isoformat()}


def _scope(ctx):
    everything, scopes = authz.review_scope(ctx.actor_id, GRANT)
    if not everything and not scopes:
        raise ApiError(403, "An ad fraud grant is required", "review_grant_required")
    return everything, scopes


@operation("fraud_signal_queue", roles=authz.STAFF, mfa=True, verified_email=True, budget="review")
def fraud_signal_queue(ctx, data):
    fields = parse(data, PAGE)
    everything, scopes = _scope(ctx)
    cursor, limit = page_params(fields, limits.PAGE_SIZE)
    query = (FraudSignal.objects.filter(state=FraudSignal.State.OPEN)
             .exclude(campaign__advertiser__memberships__account_id=ctx.actor_id).order_by("id"))
    if not everything:
        query = query.filter(campaign__advertiser_id__in=scopes)
    if cursor is not None:
        query = query.filter(id__gt=cursor)
    rows = list(query.distinct()[:limit + 1])
    with transaction.atomic():
        security_audit.record("advertising.fraud_queue_read", ctx.actor_id, "account", ctx.actor_id)
    return Result(200, page(rows, limit, signal_view))


@operation("fraud_signal_case", roles=authz.STAFF, mfa=True, verified_email=True, budget="review")
def fraud_signal_case(ctx, data):
    fields = parse(data, {"signal_id": (uuid_text, True)})
    signal = FraudSignal.objects.select_related("campaign").filter(pk=fields["signal_id"]).first()
    if signal is None:
        raise not_found()
    advertiser_id = signal.campaign.advertiser_id
    if not authz.has_grant(ctx.actor_id, GRANT, advertiser_id) or authz.ever_member(ctx.actor_id, advertiser_id):
        raise not_found()
    with transaction.atomic():
        security_audit.record("advertising.fraud_case_read", ctx.actor_id, "advertiser", advertiser_id)
    return Result(200, signal_view(signal))

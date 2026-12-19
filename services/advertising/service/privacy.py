"""Advertising erasure/export participation without changing campaign or billing evidence."""
import uuid

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from .events import (
    ERASURE_CONFIRMED, ERASURE_REQUESTED, EXPORT_DELIVERED, EXPORT_REQUESTED, SERVICE,
    accept_once, record_reply,
)
from .models import (
    AdDecision, AdEvent, Advertiser, AdvertiserInvitation, AdvertiserMembership, AdvertisingGrant, AuditEvent, Campaign,
    CampaignBudgetChange, CampaignReviewDecision, CampaignStateEvent, Creative, CreativeAppeal,
    CreativeAppealDecision, CreativeReviewDecision, CreativeVersion, VerificationDecision,
    VerificationCase, VerificationEvidence,
)

EXPORT_ROW_LIMIT = 5000


def _request(payload):
    if not isinstance(payload, dict) or set(payload) != {"request_id", "account_id", "service"} \
            or payload["service"] != SERVICE:
        raise ValueError("Invalid Advertising privacy request")
    for field in ("request_id", "account_id"):
        try:
            if str(uuid.UUID(payload[field])) != payload[field]:
                raise ValueError
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ValueError("Invalid Advertising privacy request") from None
    return payload["request_id"], payload["account_id"]


def erase(event_id, payload):
    request_id, account_id = _request(payload)
    with transaction.atomic():
        if not accept_once(event_id, ERASURE_REQUESTED):
            return False
        now = timezone.now()
        memberships = AdvertiserMembership.objects.filter(
            account_id=account_id, state="active").exclude(role=AdvertiserMembership.Role.OWNER)
        invitations = AdvertiserInvitation.objects.filter(
            created_by_account_id=account_id, redeemed_at__isnull=True, revoked_at__isnull=True)
        grants = AdvertisingGrant.objects.filter(account_id=account_id, state="active")
        # Delivery keeps no other personal value: each decision stays as a non-personal delivery fact.
        unlinked = AdDecision.objects.filter(account_id=account_id).update(account_id=None)
        counts = {
            "memberships_deactivated": memberships.update(
                state="removed", removed_at=now, version=F("version") + 1),
            "invitations_revoked": invitations.update(revoked_at=now),
            "grants_revoked": grants.update(
                state="revoked", revoked_at=now, revoked_by_account_id=account_id,
                revoked_reason_code="privacy_erasure", version=F("version") + 1),
            "ad_decisions_unlinked": unlinked,
        }
        retained_checks = {
            "advertiser_ownership": Advertiser.objects.filter(created_by_account_id=account_id),
            "owner_memberships": AdvertiserMembership.objects.filter(
                account_id=account_id, role=AdvertiserMembership.Role.OWNER, state="active"),
            "verification_cases": VerificationCase.objects.filter(submitted_by_account_id=account_id),
            "verification_evidence": VerificationEvidence.objects.filter(
                case__submitted_by_account_id=account_id),
            "verification_decisions": VerificationDecision.objects.filter(decided_by_account_id=account_id),
            "campaign_history": Campaign.objects.filter(created_by_account_id=account_id),
            "campaign_review_decisions": CampaignReviewDecision.objects.filter(decided_by_account_id=account_id),
            "creative_history": Creative.objects.filter(created_by_account_id=account_id),
            "creative_review_decisions": CreativeReviewDecision.objects.filter(decided_by_account_id=account_id),
            "creative_appeals": CreativeAppeal.objects.filter(requested_by_account_id=account_id),
            "creative_appeal_decisions": CreativeAppealDecision.objects.filter(decided_by_account_id=account_id),
            "campaign_budget_history": CampaignBudgetChange.objects.filter(changed_by_account_id=account_id),
            "campaign_state_history": CampaignStateEvent.objects.filter(actor_account_id=account_id),
            "audit_events": AuditEvent.objects.filter(actor_id=account_id),
        }
        record_reply(
            ERASURE_CONFIRMED,
            {"request_id": request_id, "account_id": account_id, "service": SERVICE, "counts": counts,
             "retained": [name for name, rows in retained_checks.items() if rows.exists()]},
            account_id=account_id, correlation_id=request_id,
        )
        return True


# ---- Access export ---------------------------------------------------------
def _plain(value):
    if isinstance(value, uuid.UUID):
        return str(value)
    return value.isoformat() if hasattr(value, "isoformat") else value


def _rows(queryset, fields):
    rows = list(queryset.order_by("pk").values_list(*fields)[:EXPORT_ROW_LIMIT + 1])
    return [
        {field.replace("__", "_"): _plain(value) for field, value in zip(fields, row)}
        for row in rows[:EXPORT_ROW_LIMIT]
    ], len(rows) > EXPORT_ROW_LIMIT


def export(event_id, payload):
    request_id, account_id = _request(payload)
    with transaction.atomic():
        if not accept_once(event_id, EXPORT_REQUESTED):
            return False
        tables = {
            "memberships": (
                AdvertiserMembership.objects.filter(account_id=account_id),
                ("advertiser_id", "role", "state"),
            ),
            "advertisers_created": (
                Advertiser.objects.filter(created_by_account_id=account_id),
                ("id", "state", "verification_state"),
            ),
            "grants": (
                AdvertisingGrant.objects.filter(account_id=account_id),
                ("id", "grant", "state"),
            ),
            "invitations": (
                AdvertiserInvitation.objects.filter(Q(created_by_account_id=account_id)
                                                    | Q(redeemed_by_account_id=account_id)),
                ("id", "advertiser_id", "role"),
            ),
            "campaigns": (
                Campaign.objects.filter(created_by_account_id=account_id),
                ("id", "advertiser_id", "state", "review_state", "budget_currency"),
            ),
            "campaign_state_events": (
                CampaignStateEvent.objects.filter(actor_account_id=account_id),
                ("id", "campaign_id", "from_state", "to_state", "reason_code"),
            ),
            "campaign_budget_changes": (
                CampaignBudgetChange.objects.filter(changed_by_account_id=account_id),
                ("id", "campaign_id", "from_currency", "to_currency"),
            ),
            "ad_decisions": (
                AdDecision.objects.filter(account_id=account_id),
                ("id", "placement_key", "issued_at"),
            ),
            "ad_events": (
                AdEvent.objects.filter(decision__account_id=account_id),
                ("id", "decision_id", "kind", "received_at", "outcome"),
            ),
            "creative_versions": (
                CreativeVersion.objects.filter(created_by_account_id=account_id),
                ("id", "creative_id", "number", "state", "destination_kind", "reason_code"),
            ),
        }
        data, truncated = {}, []
        for name, (queryset, fields) in tables.items():
            data[name], cut = _rows(queryset, fields)
            if cut:
                truncated.append(name)
        withheld_checks = {
            "verification_evidence": VerificationEvidence.objects.filter(
                case__submitted_by_account_id=account_id),
            "verification_decisions": VerificationDecision.objects.filter(decided_by_account_id=account_id),
            "creative_content": CreativeVersion.objects.filter(created_by_account_id=account_id),
            "campaign_schedule_and_budgets": Campaign.objects.filter(created_by_account_id=account_id),
            "campaign_budget_values": CampaignBudgetChange.objects.filter(changed_by_account_id=account_id),
            "campaign_review_decisions": CampaignReviewDecision.objects.filter(decided_by_account_id=account_id),
            "creative_review_decisions": CreativeReviewDecision.objects.filter(decided_by_account_id=account_id),
            "creative_appeals": CreativeAppeal.objects.filter(requested_by_account_id=account_id),
            "creative_appeal_decisions": CreativeAppealDecision.objects.filter(decided_by_account_id=account_id),
            "audit_events": AuditEvent.objects.filter(actor_id=account_id),
        }
        record_reply(
            EXPORT_DELIVERED,
            {"request_id": request_id, "account_id": account_id, "service": SERVICE, "data": data,
             "withheld": [name for name, rows in withheld_checks.items() if rows.exists()],
             "truncated": truncated},
            account_id=account_id, correlation_id=request_id,
        )
        return True

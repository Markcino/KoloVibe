"""Payee eligibility for creator earnings (DEC-P2-30 P7; DR-FIN-10, DR-FIN-16).

An eligible creator is active, not restricted or suspended, at least `minimum_age_years` (18) old, has a verified
email, has accepted the creator agreement and is in a pilot jurisdiction (`jurisdictions`: Liberia, LR). Every
condition comes from the policy file's `payee_eligibility` object, and a missing or malformed value refuses.

The facts belong to Identity (and the creator agreement to its owner), never to Finance. No read path from Finance to
Identity exists, so `check` evaluates a snapshot its caller provides, and `identity_snapshot` is closed by default:
it refuses until a reviewed, signed Identity read is built. A malformed or partial snapshot is unavailable, never
eligible, and a snapshot that carries anything else (Points, balances, amounts) is refused.

Eligibility moves no money. Points never convert to money and are not an input here. There is no currency
conversion (`currency_conversion: none`): earnings are paid only in the currency they were earned in. Payouts stay
disabled: the payout minimums and schedule (DR-FIN-18) and payee identity checks (DR-FIN-19) are open, so an eligible
result is never a payout authorization.
"""
import re
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from django.utils import timezone

from . import policy

PAYOUTS_ENABLED = False  # DR-FIN-18 and DR-FIN-19 are open (DEC-P2-30, "What this record does not do")
SNAPSHOT_KEYS = {"account_id", "account_status", "restrictions", "birth_date", "email_verified",
                 "creator_agreement_accepted", "country"}
ACCOUNT_STATUSES = ("active", "restricted", "suspended", "deactivated", "pending_deletion")
CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
COUNTRY = re.compile(r"[A-Z]{2}")


class EligibilityUnavailable(RuntimeError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class ConversionRefused(ValueError):
    pass


@dataclass(frozen=True)
class Eligibility:
    account_id: str
    eligible: bool
    reasons: tuple
    payouts_enabled: bool = PAYOUTS_ENABLED


def identity_snapshot(account_id):
    """The Identity read of eligibility facts. Not built: closed by default, so nothing can treat a missing read as
    eligible."""
    raise EligibilityUnavailable("identity_read_unavailable")


def _parse(snapshot):
    if not isinstance(snapshot, dict) or set(snapshot) != SNAPSHOT_KEYS:
        raise EligibilityUnavailable("snapshot_invalid")
    try:
        account_id = str(UUID(str(snapshot["account_id"])))
        birth = snapshot["birth_date"]
        if birth is not None and not isinstance(birth, str):
            raise ValueError
        birth_date = None if birth is None else date.fromisoformat(birth)
    except (TypeError, ValueError):
        raise EligibilityUnavailable("snapshot_invalid") from None
    restrictions, country = snapshot["restrictions"], snapshot["country"]
    if (snapshot["account_status"] not in ACCOUNT_STATUSES
            or not isinstance(restrictions, list) or not all(isinstance(c, str) and CODE.fullmatch(c)
                                                             for c in restrictions)
            or type(snapshot["email_verified"]) is not bool or type(snapshot["creator_agreement_accepted"]) is not bool
            or not (country is None or isinstance(country, str) and COUNTRY.fullmatch(country))):
        raise EligibilityUnavailable("snapshot_invalid")
    return account_id, birth_date


def age_on(birth_date, today):
    return today.year - birth_date.year - ((today.month, today.day) < (birth_date.month, birth_date.day))


def check(snapshot, *, today=None):
    """Every failed condition, in the policy's order; eligible only when none fails."""
    rules = policy.eligibility_rules()
    account_id, birth_date = _parse(snapshot)
    today = today or timezone.now().date()
    failed = {
        "active": snapshot["account_status"] != "active",
        "not_restricted_or_suspended": snapshot["account_status"] in ("restricted", "suspended")
        or bool(snapshot["restrictions"]),
        "age_18_or_over": birth_date is None or age_on(birth_date, today) < rules["minimum_age_years"],
        "verified_email": not snapshot["email_verified"],
        "creator_agreement_accepted": not snapshot["creator_agreement_accepted"],
    }
    reasons = [condition for condition in rules["conditions"] if failed[condition]]
    if snapshot["country"] not in rules["jurisdictions"]:
        reasons.append("jurisdiction")
    return Eligibility(account_id, not reasons, tuple(reasons))


def payout_currency(earned_currency, requested_currency=None):
    """The currency earnings are paid in: always the currency earned. A different currency would need conversion,
    which the policy forbids (`currency_conversion: none`), so it is refused."""
    rules = policy.eligibility_rules()
    if rules["currency_conversion"] != "none":  # pragma: no cover - the reader accepts nothing else
        raise EligibilityUnavailable("policy_unavailable")
    currencies = policy.currencies()
    if earned_currency not in currencies:
        raise ConversionRefused("currency_not_approved")
    if requested_currency is not None and requested_currency != earned_currency:
        raise ConversionRefused("currency_conversion_not_allowed")
    return earned_currency

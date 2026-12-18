"""Purpose consent (DOC-205 `P2ConsentState`; DEC-P2-24 O-E04-1; DEC-P2-27 O5, DR-AD-40 option A).

Identity is the one consent authority (GD-06). A consent is opt-in **per purpose** and off by default: with no record
the purpose is not granted. Each grant or withdrawal is one append-only `ConsentRecord` that Identity writes itself,
naming the exact published wording (version, revision and SHA-256 of the file) the person was shown; the client sends
only `{granted, version}` for the purpose in the path, and nothing it sends is evidence. A version that is not the
currently published one is refused with 409 `consent_version_outdated`, and a purpose of the enum whose wording is not
published here fails closed with 503, so nothing is granted by inference.

Only `ads_delivery` and `ads_measurement` have published wording. The other enum purposes (`personalized_ads`,
`marketing_push`, `marketing_email`) stay unpublished until their owner values exist; the built marketing consent
(`legal.py`) is untouched and maps to none of them.

State is read from the database on every call and never cached, so a withdrawal takes effect on the next request.

`advertising_read` is the purpose-limited, service-authenticated read for Advertising: only the `advertising` caller,
only the two advertising purposes, one account at a time, and only `granted` and the wording revision come back.

Every wording text is a draft pending legal review; DEC-P2-27 O5 requires qualified counsel to confirm the legal basis
before release. `status` says so on every answer.
"""
import hashlib
import uuid
from dataclasses import dataclass, replace
from datetime import timedelta

from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .legal import APPROVED, PENDING, TEXTS
from .models import Account, ConsentRecord, PrivacyRequest

# DOC-205 P2ConsentPurpose, in contract order.
PURPOSES = ("personalized_ads", "marketing_push", "marketing_email", "ads_delivery", "ads_measurement")
ADVERTISING_PURPOSES = ("ads_delivery", "ads_measurement")
OUTDATED = "consent_version_outdated"
# An abuse bound on recorded changes per account (not a policy value): unchanged repeats record nothing and are free.
CHANGES_PER_HOUR = 60


@dataclass(frozen=True)
class Wording:
    purpose: str
    title: str
    version: str
    revision: int
    status: str
    file: str
    text: str = ""
    sha256: str = ""


def _load(entries):
    """Read each wording once; refuse to start on an unknown purpose or status, or a file not named for its version."""
    loaded = {}
    for entry in entries:
        if entry.purpose not in PURPOSES or entry.purpose in loaded:
            raise ImproperlyConfigured("Unknown or duplicate consent purpose")
        if entry.status not in (PENDING, APPROVED) or type(entry.revision) is not int or entry.revision < 1:
            raise ImproperlyConfigured(f"Invalid consent wording for {entry.purpose}")
        if entry.file != f"consent-{entry.purpose}-{entry.version}.md":
            raise ImproperlyConfigured(f"Consent wording {entry.file} is not named for its version")
        raw = (TEXTS / entry.file).read_bytes()
        loaded[entry.purpose] = replace(entry, text=raw.decode("utf-8"), sha256=hashlib.sha256(raw).hexdigest())
    return loaded


# The currently published wording per purpose. A new wording is a new file, a new version and the next revision,
# never an edit in place; a grant given against an older wording no longer counts (see `current`).
WORDINGS = _load((
    Wording("ads_delivery", "Sponsored items", "2026-12-13", 1, PENDING, "consent-ads_delivery-2026-12-13.md"),
    Wording("ads_measurement", "Counting sponsored items", "2026-12-13", 1, PENDING,
            "consent-ads_measurement-2026-12-13.md"),
))


def _latest(account_id, purpose):
    return (ConsentRecord.objects.filter(account_id=account_id, purpose=purpose)
            .order_by("-recorded_at", "-id").first())


def current(account_id, purpose):
    """(granted, record): granted only when the latest record grants the exact currently published wording."""
    wording = WORDINGS.get(purpose)
    row = _latest(account_id, purpose)
    granted = bool(wording and row and row.granted and (row.version, row.revision, row.wording_hash)
                   == (wording.version, wording.revision, wording.sha256))
    return granted, row


def view(account_id, purpose):
    """DOC-205 P2ConsentView for one published purpose."""
    wording = WORDINGS[purpose]
    granted, row = current(account_id, purpose)
    return {"purpose": purpose, "granted": granted, "policy_version": wording.version, "version": wording.revision,
            "recorded_at": row.recorded_at.isoformat() if row else None, "title": wording.title,
            "status": wording.status, "wording_sha256": wording.sha256, "text": wording.text}


def views(account_id):
    return {"items": [view(account_id, purpose) for purpose in PURPOSES if purpose in WORDINGS], "next_cursor": None}


def export_part(account):
    """Privacy export: every consent record of the person, with the wording it named (never another account's)."""
    return {"consent_records": [
        {"evidence_id": str(row.id), "purpose": row.purpose, "granted": row.granted, "version": row.version,
         "revision": row.revision, "wording_hash": row.wording_hash, "source": row.source,
         "recorded_at": row.recorded_at.isoformat()}
        for row in ConsentRecord.objects.filter(account=account).order_by("recorded_at", "id")]}


def _over_budget(account_id, now):
    return ConsentRecord.objects.filter(account_id=account_id,
                                        recorded_at__gt=now - timedelta(hours=1)).count() >= CHANGES_PER_HOUR


@never_cache
@require_POST
def manage(request):
    """Gateway only, for the signed-in person: `get` all published purposes, or `set` one purpose."""
    from .accounts import _body, _error, _locked_account, _session_for_access
    from .security_audit import record
    if getattr(request, "service_caller", None) != "gateway":
        return _error("Forbidden", 403)
    try:
        data = _body(request, {"access_token", "operation", "purpose", "granted", "version"})
        operation = data.get("operation")
        expected = {"get": {"access_token", "operation"},
                    "set": {"access_token", "operation", "purpose", "granted", "version"}}.get(operation)
        if expected is None or set(data) != expected or not isinstance(data["access_token"], str):
            raise ValueError
        if operation == "set" and (data["purpose"] not in PURPOSES or type(data["granted"]) is not bool
                                   or not isinstance(data["version"], str) or not 1 <= len(data["version"]) <= 40):
            raise ValueError
        session = _session_for_access(data["access_token"])
    except (ValueError, KeyError, TypeError, UnicodeError):
        return _error("Invalid consent request")
    if session is None:
        return _error("Unauthorized", 401)
    if operation == "get":
        return JsonResponse(views(session.account_id))
    purpose = data["purpose"]
    wording = WORDINGS.get(purpose)
    if wording is None:
        return _error("Consent wording is not published for this purpose", 503)
    if data["version"] != wording.version:
        return JsonResponse({"detail": "A newer consent wording must be shown", "code": OUTDATED}, status=409)
    with transaction.atomic():
        account = _locked_account(session)
        if account is None:
            return _error("Unauthorized", 401)
        granted, _ = current(account.id, purpose)
        if granted != data["granted"]:
            now = timezone.now()
            if _over_budget(account.id, now):
                return _error("Too many consent changes", 429)
            ConsentRecord.objects.create(account=account, purpose=purpose, version=wording.version,
                                         revision=wording.revision, granted=data["granted"],
                                         wording_hash=wording.sha256, source=ConsentRecord.Source.CONSENT_API,
                                         recorded_at=now)
            record("account.consent_changed", account.id)
    return JsonResponse(view(session.account_id, purpose))


@never_cache
@require_POST
def advertising_read(request):
    """Advertising only: is one account's advertising purpose granted now? `{granted, version}`, nothing else."""
    from .accounts import _body, _error
    if getattr(request, "service_caller", None) != "advertising":
        return _error("Forbidden", 403)
    try:
        data = _body(request, {"account_id", "purpose"})
        if set(data) != {"account_id", "purpose"} or data["purpose"] not in ADVERTISING_PURPOSES:
            raise ValueError
        account_id = uuid.UUID(data["account_id"]) if isinstance(data["account_id"], str) else None
        if account_id is None:
            raise ValueError
    except (ValueError, TypeError, UnicodeError):
        return _error("Invalid consent read")
    purpose = data["purpose"]
    wording = WORDINGS.get(purpose)
    granted = False
    if wording is not None and Account.objects.filter(pk=account_id, is_active=True).exists() and not (
            PrivacyRequest.objects.filter(account_id=account_id, kind=PrivacyRequest.Kind.DELETION,
                                          status__in=(PrivacyRequest.Status.PROCESSING,
                                                      PrivacyRequest.Status.COMPLETED)).exists()):
        granted, _ = current(account_id, purpose)
    return JsonResponse({"account_id": str(account_id), "purpose": purpose, "granted": granted,
                         "version": wording.revision if granted else None})

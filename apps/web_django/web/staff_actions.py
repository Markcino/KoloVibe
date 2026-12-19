"""Shared plumbing for the Events, Advertising and notification administration pages (audit WC-04 to WC-07).

The pages in `events_admin_views.py`, `advertising_views.py` and `notification_views.py` are table-driven: each review
queue, enforcement action and grant store is a spec, and this module carries the parts every spec shares, the same
way `finance_views.py` and `business_views.py` do for theirs:

* signed, session-bound, expiring intents (`sign` and `open_intent`) that bind the write to this person, this session,
  this object and this one operation, and carry its Idempotency-Key, so a repeated form submission cannot apply
  twice. A confirmation step re-signs the exact command it shows, so the browser never supplies it again;
* strict form and query checks, before any Gateway call;
* Identity step-up (Decision G) the way the event-replay and Finance pages obtain it: the person re-enters their
  password, the console asks `POST /me/step-up` for the DOC-205 operationId as the purpose, the path resource and
  the action digest of the exact command it then forwards, and sends the proof once with that write;
* fixed copy for refusals, chosen by the owning service's refusal code; the console never echoes a service's text.

Nothing here decides. The Gateway checks the role, MFA and verified email; the owning service checks the grant, the
scope, conflicts of interest, separation of duties, versions and policy versions on every call.
"""

import hashlib
import json
import re
import secrets
from datetime import datetime

from django.core import signing
from django.http import HttpResponseNotAllowed
from django.shortcuts import render

from . import views
from .api_contracts import valid_id

SALT = "admin-staff"
INTENT_MAX_AGE = 900
KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")
CODE = re.compile(r"[a-z][a-z0-9_]{0,79}")  # DOC-205 reason_code and policy_version: ^[a-z][a-z0-9_]*$, at most 80
AMOUNT = re.compile(r"(0|[1-9][0-9]*)(\.[0-9]+)?")
CURRENCY = re.compile(r"[A-Z]{3}")
RESPONSE_LIMIT = 262144
MAX_PAGE = 100
MAX_VERSION = 2_147_483_647
STAFF = ("moderator", "administrator")
ADMINISTRATOR = ("administrator",)
REASON_HELP = ("Lower-case letters, digits and underscores, starting with a letter, at most 80 characters. The owning "
               "service accepts only codes from its reviewed policy.")

# Fixed copy for the refusal codes the Events, Advertising and Identity staff routes answer with. The code only
# selects the copy; it is never shown, and no service text is ever shown.
REFUSALS = {
    "step_up_required": ("Confirm your password again", "This action needs a fresh password confirmation for exactly "
                         "this action. Reopen the page and try again."),
    "stale_version": ("It changed since you opened it", "The item no longer has the version you saw. Reopen it and "
                      "try again."),
    "version_conflict": ("It changed since you opened it", "The setting no longer has the version you entered. "
                         "Check its current version and try again."),
    "state_conflict": ("That action isn't allowed now", "The item's current state does not allow this action. Reopen "
                       "it to see its state."),
    "claim_required": ("Claim it first", "You must hold the claim on this item before you can decide it."),
    "separation_of_duties": ("A different person must do this", "The person who took the earlier step cannot take "
                             "this one. Ask another member of staff."),
    "reviewer_conflict": ("You cannot act on this", "You are or were a member of this organization, or the account "
                          "is, so you cannot act on it."),
    "policy_version_mismatch": ("The policy version does not match", "The policy version you cited is not the "
                                "current reviewed one. Check the current policy and try again."),
    "self_grant": ("You can't grant to yourself", "Another administrator must make this change."),
    "grant_exists": ("The account already holds this grant", "Nothing was granted."),
    "review_grant_required": ("You don't hold the grant this needs", "This review needs an active grant from an "
                              "administrator."),
    "billing_grant_required": ("You don't hold the grant this needs", "Setting a sandbox rate needs an active "
                               "ad_billing grant, or the administrator role."),
    "registration_grant_required": ("You don't hold the grant this needs", "This needs an active grant from an "
                                    "administrator."),
    "idempotency_conflict": ("This form was already used", "That submission was already recorded with different "
                             "details. Reopen the page and try again."),
    "ticket_not_refundable": ("A ticket of this refund cannot be refunded", "A ticket it names was used or ended. "
                              "Reject the refund instead."),
    "refund_exceeds_payment": ("The refund would exceed what was paid", "Nothing was approved."),
    "creative_not_approved": ("The campaign needs an approved creative", "Approve a creative version first."),
    "campaign_closed": ("The campaign is closed", "Its creative cannot be approved."),
    "advertiser_not_verified": ("The advertiser is not verified", "Only a verified advertiser in good standing can "
                                "have this done."),
    "newer_version_exists": ("A newer version exists", "Only the latest creative version can be decided."),
    "mandatory_template": ("Security notices cannot be turned off", "This template is mandatory."),
    "policy_unavailable": ("The reviewed policy is not configured", "The owning service has no reviewed policy for "
                           "this action in this environment, so nothing was changed."),
}
STEP_UP_FAILED = "Your password could not be confirmed for this action. Nothing was changed."


# ---- schema primitives -------------------------------------------------------------------------------------------

def stamp(value):
    try:
        text = value[:-1] + "+00:00" if isinstance(value, str) and value.endswith("Z") else value
        return isinstance(value, str) and len(value) <= 64 and datetime.fromisoformat(text).tzinfo is not None
    except ValueError:
        return False


def code(value):
    return isinstance(value, str) and CODE.fullmatch(value) is not None


def optional(value, check):
    return value is None or check(value)


def version(value):
    return type(value) is int and 1 <= value <= MAX_VERSION


def count(value, low=0, high=MAX_VERSION):
    return type(value) is int and low <= value <= high


def text(value, high):
    return isinstance(value, str) and len(value) <= high


def money(value):
    return (isinstance(value, dict) and set(value) == {"amount", "currency"} and isinstance(value["amount"], str)
            and len(value["amount"]) <= 40 and AMOUNT.fullmatch(value["amount"]) is not None
            and isinstance(value["currency"], str) and CURRENCY.fullmatch(value["currency"]) is not None)


def shaped(item, required, allowed):
    """A dict holding every required field and nothing outside the allowlist."""
    return isinstance(item, dict) and required <= set(item) <= allowed


def valid_page(page, check, cursor=None):
    """A DOC-205 cursor page: `items` and `next_cursor` only, each item valid, ids unique, and the next cursor the
    last id (the Events and Advertising `page` helper)."""
    try:
        items = page["items"]
        if (not isinstance(page, dict) or set(page) != {"items", "next_cursor"} or not isinstance(items, list)
                or len(items) > MAX_PAGE or not all(check(item) for item in items)):
            return False
        ids = [item["id"] for item in items]
        following = page["next_cursor"]
        return (len(set(ids)) == len(ids) and cursor not in ids
                and (following is None or bool(ids) and following == ids[-1] != cursor))
    except (KeyError, TypeError, AttributeError):
        return False


def digest(operation_id, command):
    """The Events and Advertising action digest (services/events/service/step_up.py, the Gateway's events.py and
    Identity's ACTION_BOUND): SHA-256 of the canonical JSON {"operation": <operationId>, "command": <forwarded data,
    path ids included>} with sorted keys, separators "," and ":", and non-ASCII kept."""
    canonical = json.dumps({"operation": operation_id, "command": command}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


# ---- signed intents ----------------------------------------------------------------------------------------------

def sign(request, op, target, **bound):
    """An expiring token bound to this person, this session, this object and this one operation, carrying the
    Idempotency-Key for the write and anything the write must not take from the browser."""
    return signing.dumps({**views._intent(request, "staff-" + op, target), "op": op, "bound": bound,
                          "key": secrets.token_urlsafe(32)}, salt=SALT)


def open_intent(request, op, target, field="intent"):
    """(key, bound values) a valid intent for this operation and object authorises, or None."""
    try:
        data = signing.loads(request.POST.get(field, ""), salt=SALT, max_age=INTENT_MAX_AGE)
        key, bound = data.pop("key"), data.pop("bound")
        if (data.pop("op") != op or data != views._intent(request, "staff-" + op, target)
                or not isinstance(key, str) or not KEY.fullmatch(key) or not isinstance(bound, dict)):
            return None
        return key, bound
    except (signing.BadSignature, TypeError, ValueError, AttributeError, KeyError):
        return None


def strict(request, allowed, optional_fields=()):
    """The POST holds every name in `allowed`, may hold `optional_fields`, nothing else (beyond the CSRF token), each
    once."""
    fields = set(request.POST) - {"csrfmiddlewaretoken"}
    return (set(allowed) <= fields <= set(allowed) | set(optional_fields)
            and all(len(request.POST.getlist(name)) == 1 for name in fields))


def only_query(request, allowed):
    return not set(request.GET) - set(allowed) and all(len(request.GET.getlist(name)) == 1 for name in request.GET)


def guard(request, roles, methods=("GET", "HEAD")):
    """A refusal for a method or role the page does not allow (DOC-205 roles), before any Gateway call; else None."""
    if request.method not in methods:
        return HttpResponseNotAllowed([m for m in methods if m != "HEAD"])
    if request.admin_account["roles"][0] not in roles:
        return views.error_page(request, status=403)
    return None


def password(request):
    value = request.POST.get("current_password", "")
    return value if 1 <= len(value) <= 128 else None


def form_code(request, name):
    value = request.POST.get(name, "").strip()
    return value if CODE.fullmatch(value) else None


def form_version(request, name="version"):
    raw = request.POST.get(name, "").strip()
    if not raw.isdigit() or len(raw) > 10:
        return None
    value = int(raw)
    return value if version(value) else None


def form_id(request, name):
    value = request.POST.get(name, "").strip().lower()
    return value if valid_id(value) else None


# ---- responses ---------------------------------------------------------------------------------------------------

def message(request, title, text_, status):
    return render(request, "status.html", {"title": title, "message": text_, "code": status, "signed_in": True,
                                           "role": request.admin_account["roles"][0]}, status=status)


def refused(request, status, payload, *, not_yours, unavailable):
    """A Gateway or service refusal as fixed copy. 403 and 404 without an actionable code read as "not available to
    you" (the services answer an object they will not show with 404)."""
    if status == 401:
        return views._expired(request)
    reason = payload.get("code") if isinstance(payload, dict) else None
    if status in (403, 404, 409, 503) and isinstance(reason, str) and reason in REFUSALS:
        return message(request, *REFUSALS[reason], status)
    if status in (403, 404):  # one answer for both, so an unknown object reads like one the reader may not see
        return message(request, *not_yours, 403)
    if status in (400, 409, 429):
        return views._gateway_error(request, status)
    return message(request, *unavailable, 503)


def step_up(request, secret, purpose, resource, action):
    """A fresh Identity proof for exactly this write (Decision G), or a response that refuses the write.

    `resource` is None when the purpose names no object (the grant list and grant creation, notification controls);
    `action` is None when the purpose is not action-bound (notification controls)."""
    data = {"current_password": secret, "purpose": purpose}
    if resource is not None:
        data["resource_id"] = resource
    if action is not None:
        data["action_digest"] = action
    status, proof = views._api("/me/step-up", method="POST", token=request.gateway_token, data=data)
    if status == 401:
        return None, views._expired(request)
    if (status != 200 or not isinstance(proof, dict) or proof.get("purpose") != purpose
            or not isinstance(proof.get("step_up_token"), str) or not 32 <= len(proof["step_up_token"]) <= 128):
        return None, message(request, "Password not confirmed", STEP_UP_FAILED,
                             status if status in (400, 403, 429) else 503)
    return proof["step_up_token"], None


def confirm(request, *, op, target, command, title, eyebrow, summary, rows, needs_password, back, hidden, danger=True,
            extra=None):
    """The confirmation step: nothing is sent until the person confirms (and, for a step-up write, re-enters their
    password). The signed confirmation carries the exact command, so the final POST names nothing else."""
    return views._render(request, "staff_confirm.html", {
        "title": title, "eyebrow": eyebrow, "summary": summary, "rows": rows, "needs_password": needs_password,
        "danger": danger, "back": back, "hidden": hidden,
        "confirmation": sign(request, "confirm-" + op, target, command=command, **(extra or {}))})


def confirmed(request, op, target):
    """(key, command, extra) from a valid confirmation for this operation and object, with the password when it was
    asked for; None when anything is missing or altered."""
    opened = open_intent(request, "confirm-" + op, target, field="confirmation")
    if opened is None:
        return None
    key, bound = opened
    command = bound.pop("command", None)
    if not isinstance(command, dict):
        return None
    return key, command, bound

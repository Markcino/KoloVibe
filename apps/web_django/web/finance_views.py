"""C2 Finance console (#317; DEC-P2-30 P6 and P7; audit WC-02): Finance grants and period close, administrators only.

Pages over the Finance staff routes the Gateway serves behind its `finance` capability (PR #467; DOC-205 `local`):

* `GET /admin/finance/grants` (p2_get_admin_finance_grants) and `POST /admin/finance/grants`
  (p2_post_admin_finance_grants): the sandbox grants, and the first administrator's request to grant or revoke one;
* `GET /admin/finance/grant-changes` and `POST /admin/finance/grant-changes/{id}/decision`: the changes waiting for a
  second administrator, and that administrator's decision, bound to the request digest;
* `GET /admin/finance/periods`, `POST /admin/finance/periods/{id}/close-request` and `.../close-approval`: the sandbox
  periods and their two-person close.

The console decides nothing. The Gateway checks the administrator role, MFA and verified email; Finance checks the
grant, the two-administrator and two-person rules, conflicts, the request digest and the close lag. Every write needs a
fresh Identity step-up proof for exactly that write (Decision G), obtained the way the event-replay page obtains one:
the administrator re-enters their password, the console asks `POST /me/step-up` for the Finance purpose, the resource
and Finance's action digest of the exact command it then sends, and sends the proof once with the write. Writes carry
an Idempotency-Key from a signed, session-bound, expiring intent, so a repeated form submission cannot apply twice.

Every answer is checked against its DOC-205 schema (no field beyond it, every field present) before it is shown, and a
write's answer must match the command that was sent. Refusals are shown as fixed copy chosen by Finance's refusal code;
the console never echoes a service's text. Nothing here moves money: the book is the sandbox book.
"""

import hashlib
import json
import re
import secrets
from datetime import datetime, timezone as dt_timezone
from urllib.parse import urlencode

from django.core import signing
from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.debug import sensitive_post_parameters

from . import views
from .api_contracts import valid_id
from .planned_operations import FINANCE_PAGES

SALT = "admin-finance"
INTENT_MAX_AGE = 900
KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")
DIGEST = re.compile(r"[0-9a-f]{64}")
REASON = re.compile(r"[a-z][a-z0-9_]{0,63}")  # P2FinanceGrantChangeRequest.reason_code
NOTICE = "finance_notice"
RESPONSE_LIMIT = 262144
# P2FinanceGrantName: the eight Finance grants of the control model (DEC-P2-30 P6). Finance refuses any other.
GRANTS = ("fin_preparer", "fin_approver", "fin_releaser", "fin_reconciler", "fin_policy_author",
          "fin_policy_approver", "fin_auditor", "fin_fraud")
ENVIRONMENT = "sandbox"  # DR-FIN-07: grants and periods exist only for the sandbox book
ACTIONS = ("grant", "revoke")
OUTCOMES = ("approved", "rejected")
GRANT_FIELDS = {"id", "account_id", "grant", "environment", "granted_at", "revoked_at"}
CHANGE_FIELDS = {"id", "action", "account_id", "grant", "environment", "reason_code", "requested_by", "requested_at",
                 "request_digest", "state", "decided_by", "decided_at"}
PERIOD_FIELDS = {"id", "book_id", "label", "starts_at", "ends_at", "state", "earliest_close_at", "close_requested_by",
                 "close_approved_by", "closed_at"}
MAX_ITEMS = 100  # every Finance staff list: maxItems 100, next_cursor always null

# Identity step-up purposes (services/identity/service/step_up.py FINANCE_STAFF_PURPOSES), one per write.
REQUEST_PURPOSE = "finance.grant_change_request"
DECISION_PURPOSE = "finance.grant_change_decision"
CLOSE = {"close-request": ("finance.period_close_request", "closing", "close_requested_by",
                           "/admin/finance/periods/{}/close-request"),
         "close-approval": ("finance.period_close_approval", "closed", "close_approved_by",
                            "/admin/finance/periods/{}/close-approval")}

# Fixed copy for the Finance refusal codes a person can act on (services/finance/service/staff_api.py). The code
# only selects the copy; it is never shown.
REFUSALS = {
    "self_grant": ("You can't change your own Finance grant", "Another administrator must request and decide a change to your grants."),
    "second_administrator_required": ("A different administrator must decide", "The administrator who requested a grant change cannot decide it."),
    "second_person_required": ("A different person must approve", "The person who requested a period close cannot approve it."),
    "grant_required": ("You don't hold the Finance grant this needs", "Requesting a period close needs fin_preparer, approving it needs fin_approver, and reading periods needs fin_preparer, fin_approver or fin_auditor."),
    "step_up_required": ("Confirm your password again", "This change needs a fresh password confirmation for exactly this change. Reopen the page and try again."),
    "change_pending": ("A change is already waiting", "This account already has a pending change for this grant. Decide it on the Grant changes page first."),
    "grant_exists": ("The account already holds this grant", "Nothing was requested."),
    "grant_not_held": ("The account does not hold this grant", "There is nothing to revoke."),
    "exclusive_grant_conflict": ("This grant conflicts with one the account holds", "The control model does not allow one account to hold both grants."),
    "payee_conflict": ("This account is a Finance payee", "A payee (a creator with allocations or a ticket organizer) cannot hold a Finance grant."),
    "change_decided": ("This change was already decided", "Reopen the Grant changes page to see what is still waiting."),
    "request_changed": ("The request changed", "The change no longer matches what you saw. Reopen the Grant changes page and decide again."),
    "change_unknown": ("This grant change does not exist", "Reopen the Grant changes page."),
    "period_unknown": ("This period does not exist", "Reopen the Periods page."),
    "period_not_calendar_month": ("This period cannot be closed here", "Only calendar-month periods in UTC can be closed."),
    "close_lag_not_elapsed": ("This period cannot be closed yet", "A period can be closed only once its earliest close time has passed."),
    "period_not_open": ("This period is not open", "A close can be requested only for an open period. Reopen the Periods page."),
    "period_closed": ("This period is already closed", "A closed period is never reopened."),
    "close_not_requested": ("No close was requested", "A close must be requested before it can be approved."),
    "idempotency_conflict": ("This form was already used", "That submission was already recorded with different details. Reopen the page and try again."),
    "book_environment_refused": ("Only the sandbox book is managed here", "No live Finance grant or live period can be changed."),
}
UNAVAILABLE = ("Finance is unavailable", "Finance did not answer, or its staff routes are not switched on in this "
               "environment (the Gateway `finance` capability is local only and closed by default).")
NOT_AVAILABLE_TO_YOU = ("Finance periods are not available to you", REFUSALS["grant_required"][1])
STEP_UP_FAILED = "Your password could not be confirmed for this change. Nothing was changed."


# ---- schema checks (DOC-205) -----------------------------------------------------------------------------------

def _stamp(value):
    try:
        return isinstance(value, str) and len(value) <= 64 and datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def _optional(value, check):
    return value is None or check(value)


def valid_grant(item, include_revoked):
    try:
        return (isinstance(item, dict) and set(item) == GRANT_FIELDS and valid_id(item["id"])
                and valid_id(item["account_id"]) and item["grant"] in GRANTS and item["environment"] == ENVIRONMENT
                and _stamp(item["granted_at"]) and _optional(item["revoked_at"], _stamp)
                and (include_revoked or item["revoked_at"] is None))
    except (KeyError, TypeError):
        return False


def valid_change(item):
    try:
        if not (isinstance(item, dict) and set(item) == CHANGE_FIELDS and valid_id(item["id"])
                and item["action"] in ACTIONS and valid_id(item["account_id"]) and item["grant"] in GRANTS
                and item["environment"] == ENVIRONMENT and isinstance(item["reason_code"], str)
                and REASON.fullmatch(item["reason_code"]) and valid_id(item["requested_by"])
                and _stamp(item["requested_at"]) and isinstance(item["request_digest"], str)
                and DIGEST.fullmatch(item["request_digest"]) and item["state"] in ("pending", *OUTCOMES)):
            return False
        if item["state"] == "pending":
            return item["decided_by"] is None and item["decided_at"] is None
        return valid_id(item["decided_by"]) and _stamp(item["decided_at"])
    except (KeyError, TypeError):
        return False


def valid_period(item):
    try:
        if not (isinstance(item, dict) and set(item) == PERIOD_FIELDS and valid_id(item["id"])
                and valid_id(item["book_id"]) and isinstance(item["label"], str) and 1 <= len(item["label"]) <= 32
                and _stamp(item["starts_at"]) and _stamp(item["ends_at"]) and _stamp(item["earliest_close_at"])
                and item["state"] in ("open", "closing", "closed")
                and _optional(item["close_requested_by"], valid_id) and _optional(item["close_approved_by"], valid_id)
                and _optional(item["closed_at"], _stamp)):
            return False
        requested, approved, closed = (item[name] is not None for name in
                                       ("close_requested_by", "close_approved_by", "closed_at"))
        return {"open": (False, False, False), "closing": (True, False, False),
                "closed": (True, True, True)}[item["state"]] == (requested, approved, closed)
    except (KeyError, TypeError):
        return False


def valid_list(page, check):
    try:
        if (not isinstance(page, dict) or set(page) != {"items", "next_cursor"} or page["next_cursor"] is not None
                or not isinstance(page["items"], list) or len(page["items"]) > MAX_ITEMS
                or not all(check(item) for item in page["items"])):
            return False
        ids = [item["id"] for item in page["items"]]
        return len(set(ids)) == len(ids)
    except (KeyError, TypeError):
        return False


def action_digest(purpose, command):
    """Finance's action digest (services/finance/service/authority.py action_digest; Identity binds the proof to it)."""
    canonical = json.dumps({"operation": purpose, "command": command}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


# ---- signed intents --------------------------------------------------------------------------------------------

def _sign(request, op, target, **bound):
    """An expiring token bound to this administrator, this session, this object and this one operation, carrying the
    Idempotency-Key for the write (and anything else the write must not take from the browser)."""
    return signing.dumps({**views._intent(request, "finance-" + op, target), "op": op, "bound": bound,
                          "key": secrets.token_urlsafe(32)}, salt=SALT)


def _open(request, op, target):
    """(key, bound values) a valid intent for this operation and object authorises, or None."""
    try:
        data = signing.loads(request.POST.get("intent", ""), salt=SALT, max_age=INTENT_MAX_AGE)
        key, bound = data.pop("key"), data.pop("bound")
        if (data.pop("op") != op or data != views._intent(request, "finance-" + op, target)
                or not isinstance(key, str) or not KEY.fullmatch(key) or not isinstance(bound, dict)):
            return None
        return key, bound
    except (signing.BadSignature, TypeError, ValueError, AttributeError, KeyError):
        return None


def _strict(request, allowed):
    """The POST holds exactly `allowed` (and the CSRF token), each once."""
    fields = set(request.POST) - {"csrfmiddlewaretoken"}
    return fields == allowed and all(len(request.POST.getlist(name)) == 1 for name in fields)


# ---- shared plumbing ---------------------------------------------------------------------------------------------

def _administrator_only(request):
    if request.admin_account["roles"] != ["administrator"]:
        return views.error_page(request, status=403)
    return None


def _message(request, title, message, status):
    return render(request, "status.html", {"title": title, "message": message, "code": status, "signed_in": True,
                                           "role": request.admin_account["roles"][0]}, status=status)


def _refused(request, status, payload, *, read=False):
    """A Gateway or Finance refusal as fixed copy. Never the service's own words."""
    if status == 401:
        return views._expired(request)
    code = payload.get("code") if isinstance(payload, dict) else None
    if status in (403, 404, 409) and isinstance(code, str) and code in REFUSALS:
        if read and code == "grant_required":
            return _message(request, *NOT_AVAILABLE_TO_YOU, 403)
        return _message(request, *REFUSALS[code], status)
    if status in (400, 403, 409, 429):
        return views._gateway_error(request, status, payload)
    return _message(request, *UNAVAILABLE, 503)


def _step_up(request, password, purpose, resource, digest):
    """A fresh Identity proof for exactly this write (Decision G), or a response that refuses the write."""
    status, proof = views._api("/me/step-up", method="POST", token=request.gateway_token, data={
        "current_password": password, "purpose": purpose, "resource_id": resource, "action_digest": digest})
    if status == 401:
        return None, views._expired(request)
    if (status != 200 or not isinstance(proof, dict) or proof.get("purpose") != purpose
            or not isinstance(proof.get("step_up_token"), str) or not 32 <= len(proof["step_up_token"]) <= 128):
        return None, _message(request, "Password not confirmed", STEP_UP_FAILED,
                              status if status in (400, 403, 429) else 503)
    return proof["step_up_token"], None


def _context(request, section, **extra):
    return {"section": section, "planned_pages": FINANCE_PAGES, "notice": request.session.pop(NOTICE, None), **extra}


def _now():
    return datetime.now(dt_timezone.utc)


# ---- overview ------------------------------------------------------------------------------------------------------

@views.privileged
def overview(request):
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET"])
    denied = _administrator_only(request)
    if denied:
        return denied
    if request.GET:
        return views.error_page(request, status=400)
    return views._render(request, "finance_overview.html", _context(request, "overview", title="Finance"))


# ---- grants --------------------------------------------------------------------------------------------------------

def _grants_page(request, *, error=None, status=200):
    include = request.GET.get("revoked") == "1"
    path = "/admin/finance/grants" + ("?" + urlencode({"include_revoked": "true"}) if include else "")
    code, page = views._api(path, token=request.gateway_token, response_limit=RESPONSE_LIMIT)
    if code != 200:
        return _refused(request, code, page, read=True)
    if not valid_list(page, lambda item: valid_grant(item, include)):
        return _message(request, *UNAVAILABLE, 503)
    return views._render(request, "finance_grants.html", _context(
        request, "grants", title="Finance grants", items=page["items"], include_revoked=include, grants=GRANTS,
        error=error, intent=_sign(request, "grant-change-request", "grants"), me=request.admin_account["id"]),
        status=status)


@views.privileged
@sensitive_post_parameters("current_password")
def grants(request):
    if request.method not in ("GET", "HEAD", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    denied = _administrator_only(request)
    if denied:
        return denied
    if set(request.GET) - {"revoked"} or any(len(request.GET.getlist(k)) != 1 for k in request.GET) or (
            request.GET.get("revoked", "1") != "1"):
        return views.error_page(request, status=400)
    if request.method != "POST":
        return _grants_page(request)
    opened = _open(request, "grant-change-request", "grants")
    if opened is None or not _strict(request, {"intent", "action", "account_id", "grant", "reason_code",
                                               "current_password"}):
        return views.error_page(request, status=400)
    key, _ = opened
    action, grant = request.POST["action"], request.POST["grant"]
    account = request.POST["account_id"].strip().lower()
    reason, password = request.POST["reason_code"], request.POST["current_password"]
    if (action not in ACTIONS or grant not in GRANTS or not valid_id(account) or not REASON.fullmatch(reason)
            or not 1 <= len(password) <= 128):
        return _grants_page(request, status=400, error=(
            "Choose grant or revoke, a Finance grant, the account ID (8-4-4-4-12), a reason code (lower-case letters, "
            "digits and underscores, starting with a letter) and confirm your password."))
    if account == request.admin_account["id"]:
        return _message(request, *REFUSALS["self_grant"], 409)
    command = {"action": action, "account_id": account, "grant": grant, "environment": ENVIRONMENT,
               "reason_code": reason}
    digest = action_digest(REQUEST_PURPOSE, command)
    token, refusal = _step_up(request, password, REQUEST_PURPOSE, account, digest)
    if refusal is not None:
        return refusal
    status, result = views._api("/admin/finance/grants", method="POST", token=request.gateway_token, data=command,
                                idempotency_key=key, step_up_token=token)
    if status != 202:
        return _refused(request, status, result)
    if (not valid_change(result) or result["state"] != "pending" or result["request_digest"] != digest
            or result["requested_by"] != request.admin_account["id"]
            or any(result[name] != value for name, value in command.items())):
        return _message(request, "The change could not be verified", "Finance's answer did not match your request. "
                        "Check the Grant changes page before trying again.", 503)
    request.session[NOTICE] = ("Grant change requested. It changes nothing until a different administrator approves "
                               "it on the Grant changes page.")
    return redirect(reverse("finance-grant-changes"))


# ---- grant changes -------------------------------------------------------------------------------------------------

@views.privileged
def grant_changes(request):
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET"])
    denied = _administrator_only(request)
    if denied:
        return denied
    if request.GET:
        return views.error_page(request, status=400)
    status, page = views._api("/admin/finance/grant-changes", token=request.gateway_token,
                              response_limit=RESPONSE_LIMIT)
    if status != 200:
        return _refused(request, status, page, read=True)
    if not valid_list(page, lambda item: valid_change(item) and item["state"] == "pending"):
        return _message(request, *UNAVAILABLE, 503)
    me = request.admin_account["id"]
    items = [{**item, "own": me in (item["requested_by"], item["account_id"]),
              "intent": None if me in (item["requested_by"], item["account_id"]) else
              _sign(request, "grant-change-decision", item["id"], request_digest=item["request_digest"])}
             for item in page["items"]]
    return views._render(request, "finance_grant_changes.html", _context(
        request, "changes", title="Finance grant changes", items=items))


@views.privileged
@sensitive_post_parameters("current_password")
def grant_change_decision(request, target_id):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    denied = _administrator_only(request)
    if denied:
        return denied
    change = str(target_id)
    opened = _open(request, "grant-change-decision", change)
    if request.GET or opened is None or not _strict(request, {"intent", "outcome", "current_password"}):
        return views.error_page(request, status=400)
    key, bound = opened
    digest = bound.get("request_digest")
    outcome, password = request.POST["outcome"], request.POST["current_password"]
    if (set(bound) != {"request_digest"} or not isinstance(digest, str) or not DIGEST.fullmatch(digest)
            or outcome not in OUTCOMES or not 1 <= len(password) <= 128):
        return views.error_page(request, status=400)
    command = {"change_id": change, "outcome": outcome, "request_digest": digest}
    token, refusal = _step_up(request, password, DECISION_PURPOSE, change, action_digest(DECISION_PURPOSE, command))
    if refusal is not None:
        return refusal
    status, result = views._api(f"/admin/finance/grant-changes/{change}/decision", method="POST",
                                token=request.gateway_token, data={"outcome": outcome, "request_digest": digest},
                                idempotency_key=key, step_up_token=token)
    if status != 202:
        return _refused(request, status, result)
    if (not valid_change(result) or result["id"] != change or result["state"] != outcome
            or result["request_digest"] != digest or result["decided_by"] != request.admin_account["id"]):
        return _message(request, "The decision could not be verified", "Finance's answer did not match your "
                        "decision. Check the Finance grants page before trying again.", 503)
    request.session[NOTICE] = ("Grant change approved. The grant takes effect now." if outcome == "approved"
                               else "Grant change rejected. Nothing was granted or revoked.")
    return redirect(reverse("finance-grant-changes"))


# ---- periods -------------------------------------------------------------------------------------------------------

@views.privileged
def periods(request):
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET"])
    denied = _administrator_only(request)
    if denied:
        return denied
    if set(request.GET) - {"book"} or any(len(request.GET.getlist(k)) != 1 for k in request.GET):
        return views.error_page(request, status=400)
    book = request.GET.get("book")
    if book is not None and not valid_id(book):
        return views.error_page(request, status=400)
    status, page = views._api("/admin/finance/periods" + ("?" + urlencode({"book_id": book}) if book else ""),
                              token=request.gateway_token, response_limit=RESPONSE_LIMIT)
    if status != 200:
        return _refused(request, status, page, read=True)
    if not valid_list(page, valid_period) or book is not None and any(item["book_id"] != book for item in page["items"]):
        return _message(request, *UNAVAILABLE, 503)
    me, now = request.admin_account["id"], _now()
    items = []
    for item in page["items"]:
        due = datetime.fromisoformat(item["earliest_close_at"]) <= now
        op = None
        if item["state"] == "open" and due:
            op = "close-request"
        elif item["state"] == "closing" and item["close_requested_by"] != me:
            op = "close-approval"
        items.append({**item, "due": due, "op": op, "intent": _sign(request, op, item["id"]) if op else None})
    return views._render(request, "finance_periods.html", _context(
        request, "periods", title="Finance periods", items=items, book=book))


@views.privileged
@sensitive_post_parameters("current_password")
def period_close(request, target_id):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    denied = _administrator_only(request)
    if denied:
        return denied
    period = str(target_id)
    op = request.POST.get("op")
    opened = _open(request, op, period) if op in CLOSE else None
    if request.GET or opened is None or not _strict(request, {"intent", "op", "current_password"}):
        return views.error_page(request, status=400)
    key, bound = opened
    password = request.POST["current_password"]
    if bound or not 1 <= len(password) <= 128:
        return views.error_page(request, status=400)
    purpose, state, actor_field, gateway_path = CLOSE[op]
    token, refusal = _step_up(request, password, purpose, period, action_digest(purpose, {"period_id": period}))
    if refusal is not None:
        return refusal
    status, result = views._api(gateway_path.format(period), method="POST", token=request.gateway_token,
                                data={}, idempotency_key=key, step_up_token=token)
    if status != 202:
        return _refused(request, status, result)
    if (not valid_period(result) or result["id"] != period or result["state"] != state
            or result[actor_field] != request.admin_account["id"]):
        return _message(request, "The close could not be verified", "Finance's answer did not match your request. "
                        "Check the Periods page before trying again.", 503)
    request.session[NOTICE] = ("Close requested. A different administrator holding fin_approver must approve it."
                               if op == "close-request" else "Period closed. It is never reopened.")
    return redirect(reverse("finance-periods"))

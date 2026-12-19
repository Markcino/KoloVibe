"""C2 Events review pages (#317): refund review and the staff ticket read behind ticket revocation.

Read-only pages over the Events routes the Gateway now serves (DOC-205 `x-implementation: local`):

* the refund review queue (`GET /admin/refunds`, p2_get_admin_refunds) and one refund
  (`GET /admin/refunds/{id}`, p2_get_admin_refunds_id), which need an active Events `refund_review` grant;
* one ticket for staff (`GET /admin/tickets/{id}`, p2_get_admin_tickets_id), which needs the same `fraud_review` grant
  as revocation.

The console never decides who may read: the Gateway checks the role, MFA and verified email, and Events checks the
grant, the organizer scope and conflicts of interest. Every answer is shape-checked against the DOC-205 schema before
it is shown, with no field beyond the schema's allowlist; the console never echoes a service's error text. 403 and 404
both read as "not available to you" (Events answers an object it will not show with 404), and anything else as
unavailable.

Nothing here claims, decides or revokes. Those routes are built and need an Events step-up proof, which Identity
issues and the Gateway consumes and attests (PR #455), but the console has no form for them yet (audit WC-04). Only a
GET form to open a ticket by its id exists.
"""

import re
from datetime import datetime
from urllib.parse import urlencode

from django.http import HttpResponseNotAllowed
from django.shortcuts import redirect
from django.urls import reverse

from . import views
from .api_contracts import valid_id
from .planned_operations import PAGES

CODE = re.compile(r"[a-z][a-z0-9_]{0,79}")
AMOUNT = re.compile(r"(0|[1-9][0-9]*)(\.[0-9]+)?")
CURRENCY = re.compile(r"[A-Z]{3}")
KINDS = {"buyer_request", "event_cancellation", "dispute"}
ADMISSION = {"not_admitted", "admitted", "revoked", "refunded"}
# DOC-205 P2RefundView and P2TicketView: the only fields the console accepts, and the ones it requires.
REFUND_FIELDS = {"id", "state", "version", "order_id", "payment_id", "money", "reason_code", "created_at", "kind",
                 "ticket_ids", "approvals", "approvals_required", "delivery_state", "delivery_failure_code"}
DELIVERY = {"pending", "retrying", "delivery_failed"}  # audit BE-06: delivery of an approved refund to Finance
REFUND_REQUIRED = {"id", "state", "version", "order_id", "reason_code", "created_at"}
TICKET_FIELDS = {"id", "state", "version", "event_id", "order_id", "ticket_type_id", "event_title", "starts_at",
                 "admission_state"}
MAX_PAGE = 100  # P2RefundViewList.items maxItems
MAX_TICKETS = 50  # P2RefundView.ticket_ids maxItems

# Fixed copy; it never names a resource, so it cannot tell an unknown id from one the reader may not see.
REFUSED = {
    "refunds": ("Refund review is not available to you",
                "Each read needs an active Events refund_review grant covering the organizer, and you cannot review "
                "a refund for your own order or for an organizer you belong to or belonged to. The refund may also "
                "not exist."),
    "ticket": ("This ticket is not available to you",
               "Each read needs an active Events fraud_review grant covering the ticket's organizer, and you cannot "
               "read a ticket of an organizer you belong to or belonged to. The ticket may also not exist."),
}
UNAVAILABLE = ("Events review is unavailable", "Events did not answer, or its staff routes are not switched on in "
               "this environment. Try again later.")


def _stamp(value):
    try:
        return isinstance(value, str) and len(value) <= 64 and datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def _code(value):
    return isinstance(value, str) and CODE.fullmatch(value) is not None


def _count(value, low, high):
    return type(value) is int and low <= value <= high


def valid_refund(item):
    try:
        if not isinstance(item, dict) or not REFUND_REQUIRED <= set(item) <= REFUND_FIELDS:
            return False
        if not (valid_id(item["id"]) and _code(item["state"]) and type(item["version"]) is int and item["version"] >= 1
                and valid_id(item["order_id"]) and _code(item["reason_code"]) and _stamp(item["created_at"])):
            return False
        if "payment_id" in item and not valid_id(item["payment_id"]):
            return False
        if "money" in item:
            money = item["money"]
            if (not isinstance(money, dict) or set(money) != {"amount", "currency"}
                    or not isinstance(money["amount"], str) or len(money["amount"]) > 40
                    or AMOUNT.fullmatch(money["amount"]) is None
                    or not isinstance(money["currency"], str) or CURRENCY.fullmatch(money["currency"]) is None):
                return False
        if "kind" in item and item["kind"] not in KINDS:
            return False
        if "ticket_ids" in item:
            tickets = item["ticket_ids"]
            if (not isinstance(tickets, list) or len(tickets) > MAX_TICKETS or len(set(map(str, tickets))) != len(tickets)
                    or not all(valid_id(ticket) for ticket in tickets)):
                return False
        if "approvals" in item and not _count(item["approvals"], 0, 2):
            return False
        if "delivery_state" in item and item["delivery_state"] not in DELIVERY:
            return False
        if "delivery_failure_code" in item and not _code(item["delivery_failure_code"]):
            return False
        return "approvals_required" not in item or _count(item["approvals_required"], 1, 2)
    except (KeyError, TypeError):
        return False


def valid_refund_page(page, cursor):
    try:
        items = page["items"]
        if (set(page) != {"items", "next_cursor"} or not isinstance(items, list) or len(items) > MAX_PAGE
                or not all(valid_refund(item) for item in items)):
            return False
        ids = [item["id"] for item in items]
        following = page["next_cursor"]
        return (len(set(ids)) == len(ids) and cursor not in ids
                and (following is None or bool(ids) and following == ids[-1] != cursor))
    except (KeyError, TypeError, AttributeError):
        return False


def valid_ticket(item, ticket_id):
    try:
        return (isinstance(item, dict) and set(item) == TICKET_FIELDS and item["id"] == str(ticket_id)
                and _code(item["state"]) and type(item["version"]) is int and item["version"] >= 1
                and valid_id(item["event_id"]) and valid_id(item["order_id"]) and valid_id(item["ticket_type_id"])
                and isinstance(item["event_title"], str) and len(item["event_title"]) <= 200
                and _stamp(item["starts_at"]) and item["admission_state"] in ADMISSION)
    except (KeyError, TypeError):
        return False


def _refused(request, status, kind):
    """The Gateway's answer as this page shows it: never its body."""
    if status in (403, 404):
        title, message = REFUSED[kind]
    elif status in (400, 401, 429):
        return views._gateway_error(request, status)
    else:
        title, message, status = *UNAVAILABLE, 503
    return views._render(request, "events_refused.html", {
        "title": title, "message": message, "kind": kind}, status=status)


def _single(request, allowed):
    """True when the query holds only `allowed` names, each once."""
    return not set(request.GET) - allowed and all(len(request.GET.getlist(name)) == 1 for name in request.GET)


def _get_only(request, page):
    """A refusal for anything but a GET by a role the page allows (DOC-205 roles), before any Gateway call."""
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET"])
    if request.admin_account["roles"][0] not in PAGES[page]["roles"]:
        return views.error_page(request, status=403)
    return None


@views.privileged
def refunds(request):
    refusal = _get_only(request, "events-refunds")
    if refusal is not None:
        return refusal
    if not _single(request, {"cursor"}):
        return views.error_page(request, status=400)
    cursor = request.GET.get("cursor")
    if cursor is not None and not valid_id(cursor):
        return views.error_page(request, status=400)
    status, page = views._api("/admin/refunds" + ("?" + urlencode({"cursor": cursor}) if cursor else ""),
                              token=request.gateway_token, response_limit=262144)
    if status != 200:
        return _refused(request, status, "refunds")
    if not valid_refund_page(page, cursor):
        return _refused(request, 503, "refunds")
    entry = PAGES["events-refunds"]
    return views._render(request, "events_refunds.html", {
        "title": entry["title"], "eyebrow": entry["eyebrow"], "summary": entry["summary"], "gaps": entry["gaps"],
        "items": page["items"], "first_page": cursor is not None,
        "next_query": urlencode({"cursor": page["next_cursor"]}) if page["next_cursor"] else None})


@views.privileged
def refund(request, target_id):
    refusal = _get_only(request, "events-refunds")
    if refusal is not None:
        return refusal
    if request.GET:
        return views.error_page(request, status=400)
    status, item = views._api(f"/admin/refunds/{target_id}", token=request.gateway_token)
    if status != 200:
        return _refused(request, status, "refunds")
    if not valid_refund(item) or item["id"] != str(target_id):
        return _refused(request, 503, "refunds")
    return views._render(request, "events_refund.html", {
        "title": "Refund request", "refund": item, "gaps": PAGES["events-refunds"]["gaps"]})


@views.privileged
def ticket_revocation(request):
    """Revocation stays unavailable; staff can open one ticket by its id to see what a revocation would name."""
    refusal = _get_only(request, "events-ticket-revocation")
    if refusal is not None:
        return refusal
    entry = PAGES["events-ticket-revocation"]
    context = {"title": entry["title"], "eyebrow": entry["eyebrow"], "summary": entry["summary"],
               "links": entry["links"], "gaps": entry["gaps"], "error": None,
               "operations": [{"method": method, "path": path, "operation_id": operation_id, "grants": grants}
                              for method, path, operation_id, grants, _marker in entry["operations"]]}
    if not _single(request, {"ticket"}):
        return views.error_page(request, status=400)
    if "ticket" in request.GET:
        ticket = request.GET["ticket"].strip().lower()
        if valid_id(ticket):
            return redirect(reverse("events-ticket", args=[ticket]))
        context["error"] = "Enter a ticket ID in the form 8-4-4-4-12."
        return views._render(request, "events_ticket_revocation.html", context, status=400)
    return views._render(request, "events_ticket_revocation.html", context)


@views.privileged
def ticket(request, target_id):
    refusal = _get_only(request, "events-ticket-revocation")
    if refusal is not None:
        return refusal
    if request.GET:
        return views.error_page(request, status=400)
    status, item = views._api(f"/admin/tickets/{target_id}", token=request.gateway_token)
    if status != 200:
        return _refused(request, status, "ticket")
    if not valid_ticket(item, target_id):
        return _refused(request, 503, "ticket")
    return views._render(request, "events_ticket.html", {
        "title": "Ticket", "ticket": item, "gaps": PAGES["events-ticket-revocation"]["gaps"]})

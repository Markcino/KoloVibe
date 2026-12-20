"""Table-driven staff pages over the Events and Advertising Gateway admin routes (audit WC-04, WC-05, WC-06).

Three kinds of page, each described by a spec in `events_admin_views.py` or `advertising_views.py`:

* a review queue (`queue`) and its case page (`case`): the queue lists what the reviewer's grants let them see, the
  case shows one item and offers only the operations its current state allows (claim, decision, appeal decision).
  The version the write names is the one the console read, bound into the signed intent, never taken from the
  browser. A decision always passes a confirmation step; a write that needs Identity step-up asks for the password
  on that step;
* an enforcement page (`enforcement`): suspend, restore, restrict, cancel, revoke and the sandbox rate. Every one of
  these needs Identity step-up (DOC-205 x-operation-policy.step_up), so each passes the confirmation step with the
  password. No staff read of an organizer, event, advertiser or campaign version exists, so the form asks for the
  version the person saw (the ticket page, a case page or an earlier answer); the owning service refuses a stale
  one with 409 stale_version;
* a grant page (`grants`), administrators only: reading the grant list, creating a grant and revoking one each need
  a fresh step-up proof, the list included (Events and Advertising grant_list).

The console decides nothing: the Gateway checks role, MFA and verified email, the owning service everything else.
Every answer is checked against its DOC-205 shape before it is shown, and a write's answer must name the object the
write named. Nothing here moves money, charges or publishes: refunds are settled by Finance alone, and the sandbox
rate charges nothing.
"""

from urllib.parse import urlencode

from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.debug import sensitive_post_parameters

from . import staff_actions as sa
from . import views
from .api_contracts import valid_id

NOTICE = "staff_notice"
POSTS = ("GET", "HEAD", "POST")


def _notice(request):
    return request.session.pop(NOTICE, None)


def _not_yours(spec):
    return spec["refused"]


# ---- review queues -----------------------------------------------------------------------------------------------

def queue(request, spec):
    refusal = sa.guard(request, spec["roles"])
    if refusal is not None:
        return refusal
    allowed = {"cursor", "assignment"} if spec.get("assignment") else {"cursor"}
    if "find" in request.GET:  # open an item by id; the case page and the owning service still authorise it
        target = request.GET["find"].strip().lower()
        if set(request.GET) != {"find"} or not valid_id(target):
            return views.error_page(request, status=400)
        return redirect(reverse(spec["case_name"], args=[target]))
    if not sa.only_query(request, allowed):
        return views.error_page(request, status=400)
    cursor, assignment = request.GET.get("cursor"), request.GET.get("assignment")
    if cursor is not None and not valid_id(cursor) or assignment not in (None, "me", "unclaimed"):
        return views.error_page(request, status=400)
    query = {key: value for key, value in (("cursor", cursor), ("assignment", assignment)) if value}
    status, page = views._api(spec["path"] + ("?" + urlencode(query) if query else ""), token=request.gateway_token,
                              response_limit=sa.RESPONSE_LIMIT)
    if status != 200:
        return sa.refused(request, status, page, not_yours=spec["refused"], unavailable=spec["unavailable"])
    if not sa.valid_page(page, spec["valid"], cursor):
        return sa.message(request, *spec["unavailable"], 503)
    keep = {"assignment": assignment} if assignment else {}
    rows = [{"id": item["id"], "cells": [(heading, value, kind) for heading, (value, kind)
                                         in zip(spec["headings"], spec["columns"](item))]} for item in page["items"]]
    return views._render(request, "staff_queue.html", {
        "title": spec["title"], "eyebrow": spec["eyebrow"], "summary": spec["summary"], "spec": spec,
        "headings": spec["headings"], "rows": rows, "assignment": assignment, "first_page": cursor is not None,
        "case_url": spec["case_name"], "queue_url": spec["queue_name"], "notice": _notice(request),
        "hub": spec["hub"], "next_query": urlencode({**keep, "cursor": page["next_cursor"]}) if page["next_cursor"]
        else None})


def _offered(request, spec, item):
    """The operations the current answer allows, for this person's role. The service re-decides every POST."""
    me, offered = request.admin_account["id"], []
    claimed = spec.get("claimed_field")
    for op, entry in spec["ops"].items():
        if request.admin_account["roles"][0] not in entry.get("roles", spec["roles"]):
            continue
        if item[entry.get("state_key", spec.get("state_key", "state"))] not in entry["states"]:
            continue
        if claimed and entry["kind"] == "claim" and item[claimed] is not None:
            continue
        if claimed and entry["kind"] == "decision" and entry.get("mine", True) and item[claimed] != me:
            continue
        offered.append({"op": op, **entry, "reason": entry.get("reason", True), "policy": entry.get("policy", True),
                        "intent": sa.sign(request, spec["name"] + "-" + op, item["id"],
                                                             version=item["version"])})
    return offered


def _fetch(request, spec, target):
    status, item = views._api(spec["case_path"].format(target), token=request.gateway_token,
                              response_limit=sa.RESPONSE_LIMIT)
    if status != 200:
        return sa.refused(request, status, item, not_yours=spec["refused"], unavailable=spec["unavailable"]), None
    if not spec["valid"](item) or item["id"] != target:
        return sa.message(request, *spec["unavailable"], 503), None
    return None, item


@sensitive_post_parameters("current_password")
def case(request, spec, target_id):
    refusal = sa.guard(request, spec["roles"], POSTS)
    if refusal is not None:
        return refusal
    if request.GET:
        return views.error_page(request, status=400)
    target = str(target_id)
    if request.method == "POST":
        return _case_post(request, spec, target)
    refusal, item = _fetch(request, spec, target)
    if refusal is not None:
        return refusal
    return views._render(request, "staff_case.html", {
        "title": spec["noun"].capitalize(), "eyebrow": spec["eyebrow"], "spec": spec, "item": item,
        "rows": spec["rows"](item), "offered": _offered(request, spec, item), "queue_url": spec["queue_name"],
        "reason_help": sa.REASON_HELP, "notice": _notice(request), "links": spec.get("links", lambda _: ())(item)})


def _command(request, entry, bound_version):
    """The body the write sends, from validated form fields and the version the console read; or None."""
    if entry["kind"] == "claim":
        return {"version": bound_version}
    outcome = request.POST.get("outcome", "")
    if outcome not in entry["outcomes"]:
        return None
    command = {"outcome": outcome, "version": bound_version}
    if entry.get("reason", True):
        reason = sa.form_code(request, "reason_code")
        if reason is None:
            return None
        command["reason_code"] = reason
    if entry.get("policy", True):
        policy = sa.form_code(request, "policy_version")
        if policy is None:
            return None
        command["policy_version"] = policy
    return command


def _case_post(request, spec, target):
    op = request.POST.get("op", "")
    entry = spec["ops"].get(op)
    if entry is None or request.admin_account["roles"][0] not in entry.get("roles", spec["roles"]):
        return views.error_page(request, status=400 if entry is None else 403)
    name = spec["name"] + "-" + op
    if "confirmation" in request.POST:
        extra = {"current_password"} if entry.get("step_up") else set()
        opened = sa.confirmed(request, name, target)
        if opened is None or not sa.strict(request, {"confirmation", "op", *extra}):
            return views.error_page(request, status=400)
        key, command, _ = opened
        return _send(request, spec, entry, target, key, command)
    opened = sa.open_intent(request, name, target)
    fields = {"intent", "op"} | ({"outcome", "reason_code", "policy_version"} if entry["kind"] != "claim" else set())
    if not entry.get("reason", True):
        fields.discard("reason_code")
    if not entry.get("policy", True):
        fields.discard("policy_version")
    if opened is None or not sa.strict(request, fields):
        return views.error_page(request, status=400)
    key, bound = opened
    if set(bound) != {"version"} or not sa.version(bound["version"]):
        return views.error_page(request, status=400)
    command = _command(request, entry, bound["version"])
    if command is None:
        refusal, item = _fetch(request, spec, target)
        if refusal is not None:
            return refusal
        return views._render(request, "staff_case.html", {
            "title": spec["noun"].capitalize(), "eyebrow": spec["eyebrow"], "spec": spec, "item": item,
            "rows": spec["rows"](item), "offered": _offered(request, spec, item), "queue_url": spec["queue_name"],
            "reason_help": sa.REASON_HELP, "links": spec.get("links", lambda _: ())(item),
            "error": "Choose an outcome and enter the reason code and the policy version you are citing, each in "
                     "lower-case letters, digits and underscores."}, status=400)
    if entry["kind"] == "claim" and not entry.get("step_up"):
        return _send(request, spec, entry, target, key, command)
    rows = [(spec["noun"].capitalize(), target, "code"), ("Version", command["version"], "text")]
    labels = (("outcome", "Outcome"), ("reason_code", "Reason code"), ("policy_version", "Policy version"))
    rows += [(label, command[field], "code") for field, label in labels if field in command]
    return sa.confirm(request, op=name, target=target, command=command, title="Confirm: " + entry["label"].lower(),
                      eyebrow=spec["eyebrow"], summary=entry["confirm"], rows=rows,
                      needs_password=bool(entry.get("step_up")), danger=entry["kind"] != "claim",
                      back=reverse(spec["case_name"], args=[target]), hidden=(("op", op),))


def _send(request, spec, entry, target, key, command):
    token = None
    if entry.get("step_up"):
        secret = sa.password(request)
        if secret is None:
            return views.error_page(request, status=400)
        action = sa.digest(entry["step_up"], {**command, spec["id_field"]: target})
        token, refusal = sa.step_up(request, secret, entry["step_up"], target, action)
        if refusal is not None:
            return refusal
    status, result = views._api(entry["path"].format(target), method="POST", token=request.gateway_token,
                                data=command, idempotency_key=key, step_up_token=token,
                                response_limit=sa.RESPONSE_LIMIT)
    if status != 202:
        return sa.refused(request, status, result, not_yours=spec["refused"], unavailable=spec["unavailable"])
    claimed = spec.get("claimed_field")
    if (not spec["valid"](result) or result["id"] != target or result["version"] <= command["version"]
            or entry["kind"] == "claim" and claimed and result[claimed] != request.admin_account["id"]):
        return sa.message(request, "The result could not be verified", "The service's answer did not match your "
                          "request. Reopen the item before trying again.", 503)
    if entry["kind"] == "claim":
        request.session[NOTICE] = "Claimed. You can now decide it."
        return redirect(reverse(spec["case_name"], args=[target]))
    request.session[NOTICE] = "Decision recorded: " + command["outcome"].replace("_", " ") + "."
    return redirect(reverse(spec["queue_name"]))


# ---- enforcement -------------------------------------------------------------------------------------------------

def _enforcement_page(request, group, *, error=None, status=200, prefill=None):
    actions = [{**action, "intent": sa.sign(request, "enforce-" + action["name"], group["name"]),
                "prefill": (prefill or {}).get(action["name"])} for action in group["actions"]
               if request.admin_account["roles"][0] in action.get("roles", group["roles"])]
    return views._render(request, "staff_enforcement.html", {
        "title": group["title"], "eyebrow": group["eyebrow"], "summary": group["summary"], "actions": actions,
        "error": error, "notice": _notice(request), "reason_help": sa.REASON_HELP, "hub": group["hub"]},
        status=status)


def _action_command(request, action):
    target, number = sa.form_id(request, "target_id"), sa.form_version(request)
    if target is None or number is None:
        return None, None
    if action.get("fields") == "rate":
        raw = request.POST.get("micro_minor_per_impression", "").strip()
        if not raw.isdigit() or len(raw) > 10 or not 1 <= int(raw) <= action["rate_max"]:
            return None, None
        return target, {"version": number, "micro_minor_per_impression": int(raw)}
    reason = sa.form_code(request, "reason_code")
    if reason is None:
        return None, None
    return target, {"version": number, "reason_code": reason}


@sensitive_post_parameters("current_password")
def enforcement(request, group):
    refusal = sa.guard(request, group["roles"], POSTS)
    if refusal is not None:
        return refusal
    if request.method != "POST":
        if not sa.only_query(request, {"action", "target", "version"}):
            return views.error_page(request, status=400)
        prefill = None
        if request.GET:  # a link from a ticket or case page: which action, which object, which version
            name, target, number = (request.GET.get(k, "") for k in ("action", "target", "version"))
            if (name not in {a["name"] for a in group["actions"]} or not valid_id(target) or not number.isdigit()
                    or len(number) > 10 or not sa.version(int(number))):
                return views.error_page(request, status=400)
            prefill = {name: {"target": target, "version": int(number)}}
        return _enforcement_page(request, group, prefill=prefill)
    if request.GET:
        return views.error_page(request, status=400)
    actions = {a["name"]: a for a in group["actions"]}
    action = actions.get(request.POST.get("action", ""))
    if action is None or request.admin_account["roles"][0] not in action.get("roles", group["roles"]):
        return views.error_page(request, status=400)
    if "confirmation" in request.POST:
        opened = sa.confirmed(request, "enforce-" + action["name"], group["name"])
        if opened is None or not sa.strict(request, {"confirmation", "action", "current_password"}):
            return views.error_page(request, status=400)
        key, command, extra = opened
        target = extra.get("object_id")
        if not valid_id(target):
            return views.error_page(request, status=400)
        return _enforce(request, group, action, key, target, command)
    opened = sa.open_intent(request, "enforce-" + action["name"], group["name"])
    fields = {"intent", "action", "target_id", "version"} | (
        {"micro_minor_per_impression"} if action.get("fields") == "rate" else {"reason_code"})
    if opened is None or not sa.strict(request, fields):
        return views.error_page(request, status=400)
    target, command = _action_command(request, action)
    if command is None:
        return _enforcement_page(request, group, status=400, error=(
            f"{action['label']}: enter the {action['noun']} ID (8-4-4-4-12), its current version (a whole number) "
            + ("and the rate in micro-minor units per impression (a whole number)." if action.get("fields") == "rate"
               else "and a reason code (lower-case letters, digits and underscores).")))
    rows = [(action["noun"].capitalize(), target, "code"), ("Version you saw", command["version"], "text")]
    rows += [(label, command[field], "code") for field, label in (
        ("reason_code", "Reason code"), ("micro_minor_per_impression", "Micro-minor units per impression"))
        if field in command]
    return sa.confirm(request, op="enforce-" + action["name"], target=group["name"], command=command,
                      title="Confirm: " + action["label"].lower(), eyebrow=group["eyebrow"],
                      summary=action["confirm"], rows=rows, needs_password=True, back=reverse(group["name"]),
                      hidden=(("action", action["name"]),), extra={"object_id": target})


def _enforce(request, group, action, key, target, command):
    secret = sa.password(request)
    if secret is None:
        return views.error_page(request, status=400)
    action_digest = sa.digest(action["operation"], {**command, action["id_field"]: target})
    token, refusal = sa.step_up(request, secret, action["operation"], target, action_digest)
    if refusal is not None:
        return refusal
    status, result = views._api(action["path"].format(target), method="POST", token=request.gateway_token,
                                data=command, idempotency_key=key, step_up_token=token)
    if status != action.get("status", 202):
        return sa.refused(request, status, result, not_yours=group["refused"], unavailable=group["unavailable"])
    if not action["valid"](result) or not action["matches"](result, target, command):
        return sa.message(request, "The result could not be verified", "The service's answer did not match your "
                          "request. Check the item before trying again.", 503)
    request.session[NOTICE] = action["done"](result)
    return redirect(reverse(group["name"]))


# ---- grants ------------------------------------------------------------------------------------------------------

def valid_grant(item):
    try:
        return (sa.shaped(item, GRANT_FIELDS, GRANT_FIELDS) and valid_id(item["id"]) and valid_id(item["account_id"])
                and sa.code(item["grant"]) and sa.optional(item["scope_id"], valid_id)
                and item["state"] in ("requested", "approved", "active", "revoked", "expired", "rejected")
                and valid_id(item["requested_by"]) and sa.optional(item["approved_by"], valid_id)
                and sa.optional(item["expires_at"], sa.stamp) and sa.version(item["version"]))
    except (KeyError, TypeError):
        return False


GRANT_FIELDS = {"id", "account_id", "grant", "scope_id", "state", "requested_by", "approved_by", "expires_at",
                "version"}


def _grants_page(request, store, *, items=None, next_cursor=None, error=None, status=200):
    me = request.admin_account["id"]
    listed = None
    if items is not None:
        listed = [{**item, "own": item["account_id"] == me,
                   "intent": sa.sign(request, "grant-revoke", store["name"]) if item["state"] == "active" else None}
                  for item in items]
    return views._render(request, "staff_grants.html", {
        "title": store["title"], "eyebrow": store["eyebrow"], "summary": store["summary"], "store": store,
        "kinds": store["kinds"], "items": listed, "error": error, "notice": _notice(request), "hub": store["hub"],
        "list_intent": sa.sign(request, "grant-list", store["name"]),
        "next_intent": sa.sign(request, "grant-list", store["name"], cursor=next_cursor) if next_cursor else None,
        "create_intent": sa.sign(request, "grant-create", store["name"]),
        "revoke_intent": sa.sign(request, "grant-revoke", store["name"]), "reason_help": sa.REASON_HELP},
        status=status)


def _refuse_grants(request, store, status, payload):
    return sa.refused(request, status, payload, not_yours=store["refused"], unavailable=store["unavailable"])


@sensitive_post_parameters("current_password")
def grants(request, store):
    refusal = sa.guard(request, sa.ADMINISTRATOR, POSTS)
    if refusal is not None:
        return refusal
    if request.GET:
        return views.error_page(request, status=400)
    if request.method != "POST":
        return _grants_page(request, store)
    form = request.POST.get("form", "")
    if form == "list":
        return _grant_list(request, store)
    if form == "create":
        return _grant_create(request, store)
    if form == "revoke":
        return _grant_revoke(request, store)
    return views.error_page(request, status=400)


def _grant_list(request, store):
    opened = sa.open_intent(request, "grant-list", store["name"])
    if opened is None or not sa.strict(request, {"intent", "form", "current_password"}):
        return views.error_page(request, status=400)
    _, bound = opened
    cursor = bound.get("cursor")
    if set(bound) - {"cursor"} or cursor is not None and not valid_id(cursor):
        return views.error_page(request, status=400)
    secret = sa.password(request)
    if secret is None:
        return views.error_page(request, status=400)
    query = {"cursor": cursor} if cursor else {}
    token, refusal = sa.step_up(request, secret, store["list_op"], None, sa.digest(store["list_op"], query))
    if refusal is not None:
        return refusal
    status, page = views._api(store["path"] + ("?" + urlencode(query) if query else ""), token=request.gateway_token,
                              step_up_token=token, response_limit=sa.RESPONSE_LIMIT)
    if status != 200:
        return _refuse_grants(request, store, status, page)
    if not sa.valid_page(page, lambda item: valid_grant(item) and item["grant"] in store["kinds"], cursor):
        return sa.message(request, *store["unavailable"], 503)
    return _grants_page(request, store, items=page["items"], next_cursor=page["next_cursor"])


def _grant_create(request, store):
    if "confirmation" in request.POST:
        opened = sa.confirmed(request, "grant-create", store["name"])
        if opened is None or not sa.strict(request, {"confirmation", "form", "current_password"}):
            return views.error_page(request, status=400)
        key, command, _ = opened
        return _grant_write(request, store, key, command)
    opened = sa.open_intent(request, "grant-create", store["name"])
    if opened is None or not sa.strict(request, {"intent", "form", "account_id", "grant", "scope_id", "expires_at",
                                                 "reason_code"}):
        return views.error_page(request, status=400)
    account, grant = sa.form_id(request, "account_id"), request.POST["grant"]
    scope_raw, expires = request.POST["scope_id"].strip(), request.POST["expires_at"].strip()
    scope = sa.form_id(request, "scope_id") if scope_raw else None
    reason = sa.form_code(request, "reason_code")
    if (account is None or grant not in store["kinds"] or scope_raw and scope is None or reason is None
            or expires and not sa.stamp(expires) or grant == store["registration"] and scope is not None):
        return _grants_page(request, store, status=400, error=(
            f"Enter the account ID (8-4-4-4-12), a grant, an optional {store['scope_noun']} ID (not for the "
            f"registration grant), an optional expiry as an ISO 8601 time with its offset, and a reason code."))
    if account == request.admin_account["id"]:
        return sa.message(request, *sa.REFUSALS["self_grant"], 409)
    command = {"account_id": account, "grant": grant, "reason_code": reason}
    if scope:
        command["scope_id"] = scope
    if expires:
        command["expires_at"] = expires
    rows = [("Account", account, "code"), ("Grant", grant, "code"),
            (store["scope_noun"].capitalize(), scope or "Every " + store["scope_noun"], "code"),
            ("Expires", expires or "No expiry", "text"), ("Reason code", reason, "code")]
    return sa.confirm(request, op="grant-create", target=store["name"], command=command, title="Confirm: create grant",
                      eyebrow=store["eyebrow"], summary=store["create_confirm"], rows=rows, needs_password=True,
                      back=reverse(store["name"]), hidden=(("form", "create"),), danger=False)


def _grant_write(request, store, key, command):
    secret = sa.password(request)
    if secret is None:
        return views.error_page(request, status=400)
    token, refusal = sa.step_up(request, secret, store["create_op"], None, sa.digest(store["create_op"], command))
    if refusal is not None:
        return refusal
    status, result = views._api(store["path"], method="POST", token=request.gateway_token, data=command,
                                idempotency_key=key, step_up_token=token)
    if status != 202:
        return _refuse_grants(request, store, status, result)
    if (not valid_grant(result) or result["state"] != "active" or result["account_id"] != command["account_id"]
            or result["grant"] != command["grant"] or result["scope_id"] != command.get("scope_id")
            or result["approved_by"] != request.admin_account["id"]):
        return sa.message(request, "The grant could not be verified", "The service's answer did not match your "
                          "request. Show the grants before trying again.", 503)
    request.session[NOTICE] = "Grant created. It applies to the next check at once."
    return redirect(reverse(store["name"]))


def _grant_revoke(request, store):
    if "confirmation" in request.POST:
        opened = sa.confirmed(request, "grant-revoke", store["name"])
        if opened is None or not sa.strict(request, {"confirmation", "form", "current_password"}):
            return views.error_page(request, status=400)
        key, command, _ = opened
        grant = command.get("grant_id")
        secret = sa.password(request)
        if set(command) != {"grant_id"} or not valid_id(grant) or secret is None:
            return views.error_page(request, status=400)
        token, refusal = sa.step_up(request, secret, store["revoke_op"], grant, sa.digest(store["revoke_op"], command))
        if refusal is not None:
            return refusal
        status, result = views._api(store["revoke_path"].format(grant), method="DELETE", token=request.gateway_token,
                                    idempotency_key=key, step_up_token=token)
        if status != 204:
            return _refuse_grants(request, store, status, result)
        request.session[NOTICE] = "Grant revoked. Every later check refuses it."
        return redirect(reverse(store["name"]))
    opened = sa.open_intent(request, "grant-revoke", store["name"])
    grant = sa.form_id(request, "grant_id")
    if opened is None or not sa.strict(request, {"intent", "form", "grant_id"}):
        return views.error_page(request, status=400)
    if grant is None:
        return _grants_page(request, store, status=400, error="Enter the grant ID (8-4-4-4-12) to revoke.")
    return sa.confirm(request, op="grant-revoke", target=store["name"], command={"grant_id": grant},
                      title="Confirm: revoke grant", eyebrow=store["eyebrow"], summary=store["revoke_confirm"],
                      rows=[("Grant", grant, "code")], needs_password=True, back=reverse(store["name"]),
                      hidden=(("form", "revoke"),))

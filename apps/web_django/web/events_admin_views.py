"""Events administration in the privileged console (audit WC-04 and WC-05; issues 319 and 320; DEC-P2-30 P4 and P5).

Pages over the Events admin routes the Gateway serves behind its `event_admin` capability (closed by default):

* refund review: claim and decide a refund (`/admin/refunds/{id}/claim`, `.../decision`), each with Identity step-up
  bound to the exact command (PR #455). Approval above the threshold needs a second, different approver; Finance
  alone settles a refund, and the console never moves money;
* ticket disputes (`/admin/disputes`): queue, case, claim, and the decision (dismiss, refund, reinstate) with step-up;
* organizer verification (`/admin/organizers/verification`) and event review (`/admin/events/review`): queue, case,
  claim and decision, citing the reviewed policy version;
* enforcement: organizer restrict, suspend and restore, event suspend, restore and cancel, and ticket revocation, each
  with step-up;
* Events grants (`/admin/event-grants`), administrators only: list, create and revoke, each with step-up.

Reason codes and policy versions come from the Events reviewed policy file, which the console does not read: the
reviewer enters the code and the version they cite, and Events refuses anything else (400, or 409
policy_version_mismatch). The shared plumbing is `staff_actions.py` and `staff_review.py`.
"""

from django.urls import reverse

from . import staff_actions as sa
from . import staff_review, views
from .api_contracts import valid_id
from .event_views import valid_refund, valid_ticket

EYEBROW = "Events · administration"
UNAVAILABLE = ("Events administration is unavailable", "Events did not answer, or its staff routes are not switched "
               "on in this environment (the Gateway `event_admin` capability is closed by default). Try again later.")


def _refused(grant):
    return ("This is not available to you", f"It needs an active Events {grant} grant covering the organizer, and you "
            "cannot act on an organizer you belong to or belonged to, or on your own submission. It may also not "
            "exist.")


# ---- DOC-205 shapes ----------------------------------------------------------------------------------------------

CASE_FIELDS = {"id", "organization_id", "state", "version", "claimed_by", "evidence", "reason_code"}
CASE_STATES = ("submitted", "claimed", "information_requested", "approved", "rejected")


def valid_verification_case(item):
    """P2VerificationCase (Events organizer and Advertising advertiser verification share it)."""
    try:
        evidence = item["evidence"]
        return (sa.shaped(item, CASE_FIELDS, CASE_FIELDS) and valid_id(item["id"])
                and valid_id(item["organization_id"]) and item["state"] in CASE_STATES and sa.version(item["version"])
                and sa.optional(item["claimed_by"], valid_id) and isinstance(evidence, list) and len(evidence) <= 20
                and all(sa.shaped(e, {"kind", "reference"}, {"kind", "reference"}) and sa.code(e["kind"])
                        and sa.text(e["reference"], 1000) for e in evidence)
                and sa.optional(item["reason_code"], sa.code))
    except (KeyError, TypeError):
        return False


REVISION_FIELDS = {"id", "event_id", "revision", "state", "candidate", "submitted_by", "claimed_by", "version"}
REVISION_STATES = ("draft", "submitted", "claimed", "changes_requested", "approved", "rejected", "superseded")
CANDIDATE_REQUIRED = {"title", "starts_at", "ends_at", "timezone"}
CANDIDATE_FIELDS = CANDIDATE_REQUIRED | {"description", "venue_id"}


def valid_revision(item):
    try:
        candidate = item["candidate"]
        return (sa.shaped(item, REVISION_FIELDS, REVISION_FIELDS) and valid_id(item["id"])
                and valid_id(item["event_id"]) and sa.count(item["revision"], 1) and item["state"] in REVISION_STATES
                and sa.shaped(candidate, CANDIDATE_REQUIRED, CANDIDATE_FIELDS) and sa.text(candidate["title"], 200)
                and sa.stamp(candidate["starts_at"]) and sa.stamp(candidate["ends_at"])
                and sa.text(candidate["timezone"], 200) and sa.text(candidate.get("description", ""), 6000)
                and ("venue_id" not in candidate or valid_id(candidate["venue_id"]))
                and valid_id(item["submitted_by"]) and sa.optional(item["claimed_by"], valid_id)
                and sa.version(item["version"]))
    except (KeyError, TypeError):
        return False


DISPUTE_FIELDS = {"id", "subject_type", "subject_id", "state", "reason_code", "version", "claimed_by", "created_at",
                  "due_at", "outcome"}
DISPUTE_OUTCOMES = ("dismiss", "refund", "reinstate")  # DOC-205 P2DisputeDecision; Events policy may allow fewer


def valid_dispute(item):
    try:
        return (sa.shaped(item, DISPUTE_FIELDS, DISPUTE_FIELDS) and valid_id(item["id"])
                and item["subject_type"] == "ticket" and valid_id(item["subject_id"])
                and item["state"] in ("open", "claimed", "investigating", "resolved", "dismissed")
                and sa.code(item["reason_code"]) and sa.version(item["version"])
                and sa.optional(item["claimed_by"], valid_id) and sa.stamp(item["created_at"])
                and sa.stamp(item["due_at"]) and sa.optional(item["outcome"], lambda v: v in DISPUTE_OUTCOMES))
    except (KeyError, TypeError):
        return False


ORGANIZER_REQUIRED = {"id", "state", "version", "display_name", "membership_role", "verification_state"}


def valid_organizer(item):
    try:
        return (sa.shaped(item, ORGANIZER_REQUIRED, ORGANIZER_REQUIRED | {"description"}) and valid_id(item["id"])
                and sa.code(item["state"]) and sa.version(item["version"]) and sa.text(item["display_name"], 200)
                and sa.text(item.get("description", ""), 3000) and item["membership_role"] is None
                and sa.code(item["verification_state"]))
    except (KeyError, TypeError):
        return False


EVENT_REQUIRED = {"id", "state", "version", "title", "starts_at", "ends_at", "timezone"}
EVENT_FIELDS = EVENT_REQUIRED | {"description", "image_asset_id", "venue", "revision_id", "review_state"}
VENUE_FIELDS = {"name", "address", "county", "city"}


def valid_event(item):
    try:
        venue = item.get("venue")
        return (sa.shaped(item, EVENT_REQUIRED, EVENT_FIELDS) and valid_id(item["id"]) and sa.code(item["state"])
                and sa.version(item["version"]) and sa.text(item["title"], 200)
                and sa.text(item.get("description", ""), 6000) and sa.stamp(item["starts_at"])
                and sa.stamp(item["ends_at"]) and sa.text(item["timezone"], 200)
                and ("image_asset_id" not in item or valid_id(item["image_asset_id"]))
                and ("revision_id" not in item or valid_id(item["revision_id"]))
                and ("review_state" not in item or sa.code(item["review_state"]))
                and (venue is None or sa.shaped(venue, {"name", "address", "county"}, VENUE_FIELDS)
                     and all(sa.text(value, 300) for value in venue.values())))
    except (KeyError, TypeError, AttributeError):
        return False


def _ticket(item):
    return isinstance(item, dict) and valid_ticket(item, item.get("id"))


# ---- review specs ------------------------------------------------------------------------------------------------

def _decision(label, outcomes, help_text, confirm_text, path, step_up=None, reason=True, states=("claimed",),
              state_key=None):
    entry = {"kind": "decision", "label": label, "outcomes": outcomes, "help": help_text, "confirm": confirm_text,
             "path": path, "step_up": step_up, "reason": reason, "states": states}
    if state_key:
        entry["state_key"] = state_key
    return entry


def _claim(label, help_text, path, states, step_up=None, confirm_text="", state_key=None):
    entry = {"kind": "claim", "label": label, "help": help_text, "confirm": confirm_text, "path": path,
             "step_up": step_up, "states": states}
    if state_key:
        entry["state_key"] = state_key
    return entry


VERIFICATION = {
    "name": "events-organizers", "queue_name": "events-organizer-verification",
    "case_name": "events-organizer-verification-case", "hub": "events",
    "path": "/admin/organizers/verification", "case_path": "/admin/organizers/verification/{}",
    "id_field": "case_id", "roles": sa.STAFF, "assignment": True,
    "title": "Organizer verification", "eyebrow": EYEBROW, "noun": "verification case",
    "summary": "Organizer verification cases in your organizer_review grant scope, oldest first. Evidence is read per "
               "case, never in the queue.",
    "valid": valid_verification_case, "claimed_field": "claimed_by",
    "refused": _refused("organizer_review"), "unavailable": UNAVAILABLE,
    "headings": ("Case", "Organizer", "State", "Version", "Claimed"),
    "columns": lambda i: ((i["id"], "short"), (i["organization_id"], "short"), (i["state"], "state"),
                          (i["version"], "text"), ("Yes" if i["claimed_by"] else "No", "text")),
    "rows": lambda i: [("Case", i["id"], "code"), ("Organizer", i["organization_id"], "code"),
                       ("State", i["state"], "state"), ("Version", i["version"], "text"),
                       ("Claimed by", i["claimed_by"], "code"), ("Reason code", i["reason_code"], "code")]
    + [(f"Evidence: {e['kind'].replace('_', ' ')}", e["reference"], "text") for e in i["evidence"]],
    "ops": {
        "claim": _claim("Claim this case", "Claiming makes you its reviewer. Only the claim holder can decide it.",
                        "/admin/organizers/verification/{}/claim", ("submitted",)),
        "decision": _decision(
            "Decide this case", ("approve", "reject", "changes_requested"),
            "Approve or reject the organizer, or ask the organizer for more information.",
            "The decision changes what the organizer can do.", "/admin/organizers/verification/{}/decision"),
    },
}

EVENT_REVIEW = {
    "name": "events-review", "queue_name": "events-review", "case_name": "events-review-case", "hub": "events",
    "path": "/admin/events/review", "case_path": "/admin/events/review/{}",
    "id_field": "revision_id", "roles": sa.STAFF, "assignment": True,
    "title": "Event review", "eyebrow": EYEBROW, "noun": "event revision",
    "summary": "Event revisions submitted for review in your event_review grant scope.",
    "valid": valid_revision, "claimed_field": "claimed_by",
    "refused": _refused("event_review"), "unavailable": UNAVAILABLE,
    "headings": ("Revision", "Event", "Title", "State", "Starts"),
    "columns": lambda i: ((i["id"], "short"), (i["event_id"], "short"), (i["candidate"]["title"], "text"),
                          (i["state"], "state"), (i["candidate"]["starts_at"], "time")),
    "rows": lambda i: [("Revision", i["id"], "code"), ("Event", i["event_id"], "code"),
                       ("Revision number", i["revision"], "text"), ("State", i["state"], "state"),
                       ("Version", i["version"], "text"), ("Title", i["candidate"]["title"], "text"),
                       ("Description", i["candidate"].get("description"), "text"),
                       ("Starts", i["candidate"]["starts_at"], "time"), ("Ends", i["candidate"]["ends_at"], "time"),
                       ("Time zone", i["candidate"]["timezone"], "text"),
                       ("Venue", i["candidate"].get("venue_id"), "code"), ("Submitted by", i["submitted_by"], "code"),
                       ("Claimed by", i["claimed_by"], "code")],
    "ops": {
        "claim": _claim("Claim this revision", "Claiming makes you its reviewer. Only the claim holder can decide it.",
                        "/admin/events/review/{}/claim", ("submitted",)),
        "decision": _decision(
            "Decide this revision", ("approve", "changes_requested", "reject"),
            "Approve the event for publication by its team, ask for changes, or reject it.",
            "The decision changes whether the organizer can publish the event.", "/admin/events/review/{}/decision"),
    },
}

DISPUTES = {
    "name": "events-disputes", "queue_name": "events-disputes", "case_name": "events-dispute", "hub": "events",
    "path": "/admin/disputes", "case_path": "/admin/disputes/{}",
    "id_field": "dispute_id", "roles": sa.STAFF, "assignment": True,
    "title": "Ticket disputes", "eyebrow": EYEBROW, "noun": "ticket dispute",
    "summary": "Buyer disputes of a ticket in your dispute_review grant scope, with their decision target. Ids and "
               "codes only: never the buyer's identity.",
    "valid": valid_dispute, "claimed_field": "claimed_by",
    "refused": _refused("dispute_review"), "unavailable": UNAVAILABLE,
    "headings": ("Dispute", "Ticket", "Reason", "State", "Decide by"),
    "columns": lambda i: ((i["id"], "short"), (i["subject_id"], "short"), (i["reason_code"], "code"),
                          (i["state"], "state"), (i["due_at"], "time")),
    "rows": lambda i: [("Dispute", i["id"], "code"), ("Ticket", i["subject_id"], "code"),
                       ("Reason code", i["reason_code"], "code"), ("State", i["state"], "state"),
                       ("Version", i["version"], "text"), ("Opened", i["created_at"], "time"),
                       ("Decision target", i["due_at"], "time"), ("Claimed by", i["claimed_by"], "code"),
                       ("Outcome", i["outcome"], "label")],
    "links": lambda i: ((reverse("events-ticket", args=[i["subject_id"]]), "Open the ticket"),),
    "ops": {
        "claim": _claim("Claim this dispute", "Claiming makes you its reviewer. Only the claim holder can decide it.",
                        "/admin/disputes/{}/claim", ("open",)),
        "decision": _decision(
            "Decide this dispute", DISPUTE_OUTCOMES,
            "Dismiss it, open a dispute refund (reviewed by a second person in refund review; Finance alone settles "
            "it), or reinstate a revoked ticket of a live event with a new credential.",
            "A refund outcome opens a refund for review; reinstating makes the ticket valid again.",
            "/admin/disputes/{}/decision", step_up="p2_post_admin_disputes_id_decision", reason=False,
            states=("investigating", "claimed")),
    },
}


def _refund_rows(i):
    money = i.get("money")
    return [("Refund", i["id"], "code"), ("State", i["state"], "state"), ("Version", i["version"], "text"),
            ("Kind", i.get("kind"), "label"),
            ("Amount", f"{money['amount']} {money['currency']}" if money else None, "text"),
            ("Reason code", i["reason_code"], "code"), ("Requested", i["created_at"], "time"),
            ("Approvals", f"{i.get('approvals', 0)} of {i['approvals_required']} recorded"
             if "approvals_required" in i else None, "text"),
            ("Delivery to Finance", i.get("delivery_state"), "label"),
            ("Delivery failure", i.get("delivery_failure_code"), "code"), ("Order", i["order_id"], "code"),
            ("Payment", i.get("payment_id"), "code"), ("Tickets", i.get("ticket_ids", []), "codes"),
            ("Buyer and approvers", "Not shown to reviewers.", "text")]


REFUNDS = {
    "name": "events-refunds", "queue_name": "events-refunds", "case_name": "events-refund", "hub": "events",
    "path": "/admin/refunds", "case_path": "/admin/refunds/{}", "id_field": "refund_id", "roles": sa.STAFF,
    "title": "Refund review", "eyebrow": "Events · review item", "noun": "refund request",
    "valid": valid_refund, "refused": _refused("refund_review"), "unavailable": UNAVAILABLE,
    "rows": _refund_rows,
    "links": lambda i: tuple((reverse("events-ticket", args=[t]), "Ticket " + t[:8]) for t in i.get("ticket_ids", [])),
    "ops": {
        "claim": _claim("Claim this refund", "Claiming makes you its reviewer and needs your password. The person who "
                        "gave the first approval cannot claim it again.", "/admin/refunds/{}/claim",
                        ("under_review",), step_up="p2_post_admin_refunds_id_claim",
                        confirm_text="Claiming makes you the refund's reviewer."),
        "decision": _decision(
            "Decide this refund", ("approve", "reject"),
            "Decide a refund you have claimed. Approval above the threshold waits for a second, different approver; "
            "Finance alone settles an approved refund.",
            "Approving sends the refund towards Finance (sandbox); rejecting ends it.", "/admin/refunds/{}/decision",
            step_up="p2_post_admin_refunds_id_decision", states=("under_review",)),
    },
}
# Events answers no claim holder for a refund (P2RefundView has no claimed_by), so both forms show while it waits;
# Events refuses a decision without the claim (409 claim_required).
REFUNDS["ops"]["decision"]["mine"] = False


# ---- enforcement -------------------------------------------------------------------------------------------------

def _organizer_action(verb, path, label, help_text):
    return {"name": "organizer-" + verb, "label": label, "help": help_text, "noun": "organizer",
            "path": path, "operation": f"p2_post_admin_organizers_id_{verb}",
            "id_field": "organizer_id", "valid": valid_organizer,
            "matches": lambda r, target, command: r["id"] == target and r["version"] > command["version"],
            "confirm": label + ". Restoring must be done by a different person from the one who restricted or "
                               "suspended.",
            "done": lambda r: f"Done. The organizer is now {r['state'].replace('_', ' ')} (version {r['version']})."}


def _event_action(verb, path, label, help_text):
    return {"name": "event-" + verb, "label": label, "help": help_text, "noun": "event",
            "path": path, "operation": f"p2_post_admin_events_id_{verb}", "id_field": "event_id",
            "valid": valid_event,
            "matches": lambda r, target, command: r["id"] == target and r["version"] > command["version"],
            "confirm": label + ("." if verb != "cancel" else ". Cancelling revokes every issued ticket and opens one "
                                "full refund per paid order, which Finance alone settles."),
            "done": lambda r: f"Done. The event is now {r['state'].replace('_', ' ')} (version {r['version']})."}


ENFORCEMENT = {
    "name": "events-enforcement", "hub": "events", "roles": sa.STAFF, "eyebrow": "Events · enforcement",
    "title": "Events enforcement",
    "summary": ("Restrict, suspend or restore an organizer; suspend, restore or cancel an event; revoke a ticket. Each "
                "needs your password for exactly that action. No staff read of an organizer's or event's version "
                "exists: enter the version you saw, and Events refuses a stale one. Reason codes come from the Events "
                "enforcement vocabulary."),
    "refused": ("This is not available to you", "Events refused this action for you, or the object does not exist. "
                "Staff never act on an organizer they belong to or belonged to; revoking a ticket needs an active "
                "fraud_review grant covering its organizer."),
    "unavailable": UNAVAILABLE,
    "actions": (
        _organizer_action("restrict", "/admin/organizers/{}/restrict", "Restrict an organizer",
                          "A restricted organizer keeps its events but cannot start new work."),
        _organizer_action("suspend", "/admin/organizers/{}/suspend", "Suspend an organizer",
                          "Suspension cancels nothing by itself."),
        _organizer_action("restore", "/admin/organizers/{}/restore", "Restore an organizer",
                          "Back to verified, or pending verification."),
        _event_action("suspend", "/admin/events/{}/suspend", "Suspend an event",
                      "An approved or published event leaves public listings."),
        _event_action("restore", "/admin/events/{}/restore", "Restore an event",
                      "A different person from the one who suspended it."),
        _event_action("cancel", "/admin/events/{}/cancel", "Cancel an event",
                      "Revokes its tickets and refunds every paid order in full (Finance settles)."),
        {"name": "ticket-revoke", "label": "Revoke a ticket", "noun": "ticket",
         "help": "Its next scan answers revoked. Revocation starts no refund.",
         "path": "/admin/tickets/{}/revoke", "operation": "p2_post_admin_tickets_id_revoke", "id_field": "ticket_id",
         "valid": _ticket,
         "matches": lambda r, target, command: r["id"] == target and r["state"] == "revoked",
         "confirm": "Revoke the ticket. Only an issued ticket can be revoked, and revocation starts no refund.",
         "done": lambda r: f"Ticket revoked (version {r['version']}). Its next scan answers revoked."},
    ),
}

GRANTS = {
    "name": "events-grants", "hub": "events", "path": "/admin/event-grants", "revoke_path": "/admin/event-grants/{}",
    "eyebrow": "Events · access",
    "title": "Events grants", "scope_noun": "organizer", "registration": "organizer_registration",
    "summary": "The Events grants staff need for review and enforcement (organizer_review, event_review, "
               "refund_review, dispute_review, fraud_review) and the organizer registration entitlement. Reading, "
               "creating and revoking each need your password.",
    "kinds": ("organizer_review", "event_review", "refund_review", "dispute_review", "fraud_review",
              "organizer_registration"),
    "list_op": "p2_get_admin_event_grants", "create_op": "p2_post_admin_event_grants",
    "revoke_op": "p2_delete_admin_event_grants_id",
    "create_confirm": "Create the grant. It applies to the next Events check at once.",
    "revoke_confirm": "Revoke the grant. Every later Events check refuses it at once.",
    "refused": ("Events grants are not available to you", "Only an administrator signed in with MFA can manage "
                "Events grants."),
    "unavailable": UNAVAILABLE,
}

HUB_LINKS = (
    ("events-refunds", "Refund review", "Claim and decide refunds (refund_review)."),
    ("events-disputes", "Ticket disputes", "Claim and decide disputes (dispute_review)."),
    ("events-organizer-verification", "Organizer verification", "Claim and decide verification (organizer_review)."),
    ("events-review", "Event review", "Claim and decide event revisions (event_review)."),
    ("events-ticket-revocation", "Ticket lookup and revocation", "Open a ticket by ID (fraud_review)."),
    ("events-enforcement", "Enforcement", "Organizers, events and tickets, with step-up."),
)


@views.privileged
def hub(request):
    refusal = sa.guard(request, sa.STAFF)
    if refusal is not None:
        return refusal
    if request.GET:
        return views.error_page(request, status=400)
    links = HUB_LINKS + ((("events-grants", "Events grants", "Administrators: grant and revoke Events access."),)
                         if request.admin_account["roles"] == ["administrator"] else ())
    return views._render(request, "staff_hub.html", {
        "title": "Events administration", "eyebrow": EYEBROW, "links": links,
        "summary": "Review, enforcement and access for Events. Events decides every action; Finance alone moves "
                   "money."})


@views.privileged
def queue(request, review):
    return staff_review.queue(request, SPECS[review])


@views.privileged
def case(request, review, target_id):
    return staff_review.case(request, SPECS[review], target_id)


@views.privileged
def enforcement(request):
    return staff_review.enforcement(request, ENFORCEMENT)


@views.privileged
def grants(request):
    return staff_review.grants(request, GRANTS)


SPECS = {"verification": VERIFICATION, "review": EVENT_REVIEW, "disputes": DISPUTES, "refunds": REFUNDS}

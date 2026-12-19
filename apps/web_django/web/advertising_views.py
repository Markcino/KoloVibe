"""Advertising administration in the privileged console (audit WC-06; AD E3; audit BE-03 and BE-04).

Pages over the Advertising admin routes the Gateway serves behind its `advertising_admin` capability (closed by
default):

* advertiser verification (`/admin/advertisers/verification`), campaign review (`/admin/campaigns/review`) and
  creative review (`/admin/creatives/review`): queue, case, claim and decision, citing the reviewed policy version.
  A rejected creative that its owner appealed is decided by an administrator who did not reject it
  (`/admin/creatives/appeals/{id}/decision`, AD-R-023);
* enforcement: advertiser suspend and restore, campaign suspend and restore, and the sandbox CPM rate, each with
  Identity step-up for the exact command. The rate is a sandbox value the person enters (DEC-P2-30 P3); it charges,
  reserves and publishes nothing, and live advertising stays closed;
* Advertising grants (`/admin/ad-grants`), administrators only: list, create and revoke, each with step-up.

Ad fraud signals (`/admin/advertising/fraud/`) stay a planned page until #322/PR #449 adds their reads. The shared
plumbing is `staff_actions.py` and `staff_review.py`; the verification case shape is shared with Events.
"""

from . import staff_actions as sa
from . import staff_review, views
from .api_contracts import valid_id
from .events_admin_views import _claim, _decision, valid_verification_case

EYEBROW = "Advertising · administration"
UNAVAILABLE = ("Advertising administration is unavailable", "Advertising did not answer, or its staff routes are not "
               "switched on in this environment (the Gateway `advertising_admin` capability is closed by default). "
               "Try again later.")
RATE_MAX = 1_000_000_000  # DOC-205 P2CampaignRateCommand bound: an engineering limit, not a price


def _refused(grant):
    return ("This is not available to you", f"It needs an active Advertising {grant} grant covering the advertiser, "
            "and you cannot act on an advertiser you belong to or belonged to, or on your own submission. It may "
            "also not exist.")


# ---- DOC-205 shapes ----------------------------------------------------------------------------------------------

ADVERTISER_REQUIRED = {"id", "state", "version", "display_name", "membership_role", "verification_state"}


def valid_advertiser(item):
    try:
        return (sa.shaped(item, ADVERTISER_REQUIRED, ADVERTISER_REQUIRED | {"business_id"}) and valid_id(item["id"])
                and sa.code(item["state"]) and sa.version(item["version"]) and sa.text(item["display_name"], 200)
                and item["membership_role"] is None and sa.code(item["verification_state"])
                and ("business_id" not in item or valid_id(item["business_id"])))
    except (KeyError, TypeError):
        return False


CAMPAIGN_REQUIRED = {"id", "state", "version", "name", "starts_at", "ends_at", "placement_id", "budget",
                     "review_state"}


def valid_campaign(item):
    try:
        creatives = item.get("creative_ids", [])
        return (sa.shaped(item, CAMPAIGN_REQUIRED, CAMPAIGN_REQUIRED | {"creative_ids"}) and valid_id(item["id"])
                and sa.code(item["state"]) and sa.version(item["version"]) and sa.text(item["name"], 200)
                and sa.stamp(item["starts_at"]) and sa.stamp(item["ends_at"]) and valid_id(item["placement_id"])
                and sa.money(item["budget"]) and sa.code(item["review_state"]) and isinstance(creatives, list)
                and len(creatives) <= 100 and all(valid_id(c) for c in creatives))
    except (KeyError, TypeError):
        return False


CREATIVE_REQUIRED = {"id", "state", "version", "headline", "destination", "review_state"}
CREATIVE_FIELDS = CREATIVE_REQUIRED | {"body", "asset_id", "reason_code"}
DESTINATIONS = ("business_listing", "event", "external_https")


def valid_creative(item):
    try:
        destination = item["destination"]
        return (sa.shaped(item, CREATIVE_REQUIRED, CREATIVE_FIELDS) and valid_id(item["id"])
                and sa.code(item["state"]) and sa.version(item["version"]) and sa.text(item["headline"], 120)
                and sa.text(item.get("body", ""), 500) and ("asset_id" not in item or valid_id(item["asset_id"]))
                and sa.shaped(destination, {"kind", "ref"}, {"kind", "ref"}) and destination["kind"] in DESTINATIONS
                and sa.text(destination["ref"], 2048) and sa.code(item["review_state"])
                and ("reason_code" not in item or sa.code(item["reason_code"])))
    except (KeyError, TypeError):
        return False


RATE_FIELDS = {"rate_id", "campaign_id", "currency", "micro_minor_per_impression", "set_at"}


def valid_rate(item):
    try:
        return (sa.shaped(item, RATE_FIELDS, RATE_FIELDS) and valid_id(item["rate_id"])
                and valid_id(item["campaign_id"]) and isinstance(item["currency"], str)
                and sa.CURRENCY.fullmatch(item["currency"]) is not None
                and sa.count(item["micro_minor_per_impression"], 1, RATE_MAX) and sa.stamp(item["set_at"]))
    except (KeyError, TypeError):
        return False


# ---- review specs ------------------------------------------------------------------------------------------------

def _review_ops(noun, path_claim, path_decision, help_decision, confirm_decision):
    decision = _decision("Decide this " + noun, ("approve", "changes_requested", "reject"), help_decision,
                         confirm_decision, path_decision, states=("claimed",), state_key="review_state")
    decision["mine"] = False  # Advertising answers no claim holder here; it refuses a decision without the claim
    return {"claim": _claim("Claim this " + noun, "Claiming makes you its reviewer. Only the claim holder can "
                            "decide it.", path_claim, ("submitted",), state_key="review_state"),
            "decision": decision}


VERIFICATION = {
    "name": "advertising-advertisers", "queue_name": "advertising-verification",
    "case_name": "advertising-verification-case", "hub": "advertising",
    "path": "/admin/advertisers/verification", "case_path": "/admin/advertisers/verification/{}",
    "id_field": "case_id", "roles": sa.STAFF, "assignment": True,
    "title": "Advertiser verification", "eyebrow": EYEBROW, "noun": "verification case",
    "summary": "Advertiser verification cases in your advertiser_review grant scope. Evidence is read per case.",
    "valid": valid_verification_case, "claimed_field": "claimed_by",
    "refused": _refused("advertiser_review"), "unavailable": UNAVAILABLE,
    "headings": ("Case", "Advertiser", "State", "Version", "Claimed"),
    "columns": lambda i: ((i["id"], "short"), (i["organization_id"], "short"), (i["state"], "state"),
                          (i["version"], "text"), ("Yes" if i["claimed_by"] else "No", "text")),
    "rows": lambda i: [("Case", i["id"], "code"), ("Advertiser", i["organization_id"], "code"),
                       ("State", i["state"], "state"), ("Version", i["version"], "text"),
                       ("Claimed by", i["claimed_by"], "code"), ("Reason code", i["reason_code"], "code")]
    + [(f"Evidence: {e['kind'].replace('_', ' ')}", e["reference"], "text") for e in i["evidence"]],
    "ops": {
        "claim": _claim("Claim this case", "Claiming makes you its reviewer. Only the claim holder can decide it.",
                        "/admin/advertisers/verification/{}/claim", ("submitted",)),
        "decision": _decision("Decide this case", ("approve", "reject", "changes_requested"),
                              "Approve or reject the advertiser, or ask it for more information.",
                              "The decision changes what the advertiser can do.",
                              "/admin/advertisers/verification/{}/decision"),
    },
}

CAMPAIGNS = {
    "name": "advertising-campaigns", "queue_name": "advertising-campaigns", "case_name": "advertising-campaign",
    "hub": "advertising", "path": "/admin/campaigns/review", "case_path": "/admin/campaigns/review/{}",
    "id_field": "campaign_id", "roles": sa.STAFF, "assignment": True, "state_key": "review_state",
    "title": "Campaign review", "eyebrow": EYEBROW, "noun": "campaign",
    "summary": "Campaigns submitted for review in your ad_review grant scope. No spend is shown: nothing is spent "
               "while delivery is closed.",
    "valid": valid_campaign, "refused": _refused("ad_review"), "unavailable": UNAVAILABLE,
    "headings": ("Campaign", "Name", "Review", "Starts", "Budget"),
    "columns": lambda i: ((i["id"], "short"), (i["name"], "text"), (i["review_state"], "state"),
                          (i["starts_at"], "time"), (f"{i['budget']['amount']} {i['budget']['currency']}", "text")),
    "rows": lambda i: [("Campaign", i["id"], "code"), ("Name", i["name"], "text"), ("State", i["state"], "state"),
                       ("Review", i["review_state"], "state"), ("Version", i["version"], "text"),
                       ("Starts", i["starts_at"], "time"), ("Ends", i["ends_at"], "time"),
                       ("Placement", i["placement_id"], "code"),
                       ("Configured budget (sandbox)", f"{i['budget']['amount']} {i['budget']['currency']}", "text"),
                       ("Creatives", i.get("creative_ids", []), "codes")],
    "links": lambda i: (),
    "ops": _review_ops("campaign", "/admin/campaigns/review/{}/claim", "/admin/campaigns/review/{}/decision",
                       "Approve the campaign (it needs an approved creative), ask for changes, or reject it.",
                       "Approval lets the campaign be scheduled; delivery and charging stay closed."),
}

CREATIVES = {
    "name": "advertising-creatives", "queue_name": "advertising-creatives", "case_name": "advertising-creative",
    "hub": "advertising", "path": "/admin/creatives/review", "case_path": "/admin/creatives/review/{}",
    "id_field": "version_id", "roles": sa.STAFF, "assignment": True, "state_key": "review_state",
    "title": "Creative review", "eyebrow": EYEBROW, "noun": "creative version",
    "summary": "Creative versions submitted for review in your ad_review grant scope. Destinations are shown as "
               "text and never opened from the console.",
    "valid": valid_creative, "refused": _refused("ad_review"), "unavailable": UNAVAILABLE,
    "headings": ("Version", "Headline", "Destination", "Review", "State"),
    "columns": lambda i: ((i["id"], "short"), (i["headline"], "text"), (i["destination"]["kind"], "label"),
                          (i["review_state"], "state"), (i["state"], "state")),
    "rows": lambda i: [("Creative version", i["id"], "code"), ("State", i["state"], "state"),
                       ("Review", i["review_state"], "state"), ("Version", i["version"], "text"),
                       ("Headline", i["headline"], "text"), ("Body", i.get("body"), "text"),
                       ("Destination kind", i["destination"]["kind"], "label"),
                       ("Destination", i["destination"]["ref"], "text"), ("Image asset", i.get("asset_id"), "code"),
                       ("Reason code", i.get("reason_code"), "code")],
    "ops": {
        **_review_ops("creative version", "/admin/creatives/review/{}/claim", "/admin/creatives/review/{}/decision",
                      "Approve the version (it supersedes an earlier approved one), ask for changes, or reject it.",
                      "The decision changes whether the creative can be shown once delivery opens."),
        "appeal": {**_decision("Decide the appeal", ("approve", "reject"),
                               "Administrators only, and never the administrator who rejected this version "
                               "(AD-R-023).", "The appeal decision is final for this version.",
                               "/admin/creatives/appeals/{}/decision", states=("appealed",), state_key="state"),
                   "roles": sa.ADMINISTRATOR, "mine": False},
    },
}


# ---- enforcement -------------------------------------------------------------------------------------------------

def _changed(result, target, command):
    return result["id"] == target and result["version"] > command["version"]


ENFORCEMENT = {
    "name": "advertising-enforcement", "hub": "advertising", "roles": sa.STAFF,
    "eyebrow": "Advertising · enforcement", "title": "Advertising enforcement",
    "summary": ("Suspend or restore an advertiser or a campaign, and set a campaign's sandbox rate. Each needs your "
                "password for exactly that action. No staff read of an advertiser's version exists, and a campaign's "
                "is shown only while it is in review: enter the version you saw, and Advertising refuses a stale one. "
                "Nothing here charges, reserves or publishes."),
    "refused": ("This is not available to you", "Advertising refused this action for you, or the object does not "
                "exist. Staff never act on an advertiser they belong to or belonged to; campaign enforcement needs an "
                "ad_review or ad_fraud grant, and the rate an ad_billing grant, unless you are an administrator."),
    "unavailable": UNAVAILABLE,
    "actions": (
        {"name": "advertiser-suspend", "label": "Suspend an advertiser", "noun": "advertiser",
         "help": "A suspended advertiser cannot prepare or submit campaigns.",
         "path": "/admin/advertisers/{}/suspend", "operation": "p2_post_admin_advertisers_id_suspend",
         "id_field": "advertiser_id", "valid": valid_advertiser, "matches": _changed,
         "confirm": "Suspend the advertiser.",
         "done": lambda r: f"Done. The advertiser is now {r['state'].replace('_', ' ')} (version {r['version']})."},
        {"name": "advertiser-restore", "label": "Restore an advertiser", "noun": "advertiser",
         "help": "A different person from the one who suspended it.",
         "path": "/admin/advertisers/{}/restore", "operation": "p2_post_admin_advertisers_id_restore",
         "id_field": "advertiser_id", "valid": valid_advertiser, "matches": _changed,
         "confirm": "Restore the advertiser. A different person from the one who suspended it must do this.",
         "done": lambda r: f"Done. The advertiser is now {r['state'].replace('_', ' ')} (version {r['version']})."},
        {"name": "campaign-suspend", "label": "Suspend a campaign", "noun": "campaign",
         "help": "An approved, scheduled, active or paused campaign stops.",
         "path": "/admin/campaigns/{}/suspend", "operation": "p2_post_admin_campaigns_id_suspend",
         "id_field": "campaign_id", "valid": valid_campaign, "matches": _changed,
         "confirm": "Suspend the campaign.",
         "done": lambda r: f"Done. The campaign is now {r['state'].replace('_', ' ')} (version {r['version']})."},
        {"name": "campaign-restore", "label": "Restore a campaign", "noun": "campaign",
         "help": "Back to the state it was suspended from; a different person from the one who suspended it.",
         "path": "/admin/campaigns/{}/restore", "operation": "p2_post_admin_campaigns_id_restore",
         "id_field": "campaign_id", "valid": valid_campaign, "matches": _changed,
         "confirm": "Restore the campaign. A different person from the one who suspended it must do this.",
         "done": lambda r: f"Done. The campaign is now {r['state'].replace('_', ' ')} (version {r['version']})."},
        {"name": "campaign-rate", "label": "Set a campaign's sandbox rate", "noun": "campaign", "fields": "rate",
         "rate_max": RATE_MAX, "status": 201,
         "help": "Integer micro-minor units of the campaign currency per valid impression (CPM x 1000 in minor "
                 "units). Sandbox only: it charges nothing.",
         "path": "/admin/campaigns/{}/rate", "operation": "p2_post_admin_campaigns_id_rate",
         "id_field": "campaign_id", "valid": valid_rate,
         "matches": lambda r, target, command: (r["campaign_id"] == target and r["micro_minor_per_impression"]
                                                == command["micro_minor_per_impression"]),
         "confirm": "Set the sandbox rate. It applies to impressions from now on and charges nothing.",
         "done": lambda r: (f"Sandbox rate set: {r['micro_minor_per_impression']} micro-minor {r['currency']} per "
                            "impression.")},
    ),
}

GRANTS = {
    "name": "advertising-grants", "hub": "advertising", "path": "/admin/ad-grants",
    "revoke_path": "/admin/ad-grants/{}", "eyebrow": "Advertising · access", "title": "Advertising grants",
    "scope_noun": "advertiser", "registration": "advertiser_registration",
    "summary": "The Advertising grants staff need for review and enforcement (advertiser_review, ad_review, ad_fraud, "
               "ad_billing) and the advertiser registration entitlement. Reading, creating and revoking each need "
               "your password.",
    "kinds": ("advertiser_review", "ad_review", "ad_fraud", "ad_billing", "advertiser_registration"),
    "list_op": "p2_get_admin_ad_grants", "create_op": "p2_post_admin_ad_grants",
    "revoke_op": "p2_delete_admin_ad_grants_id",
    "create_confirm": "Create the grant. It applies to the next Advertising check at once.",
    "revoke_confirm": "Revoke the grant. Every later Advertising check refuses it at once.",
    "refused": ("Advertising grants are not available to you", "Only an administrator signed in with MFA can manage "
                "Advertising grants."),
    "unavailable": UNAVAILABLE,
}

HUB_LINKS = (
    ("advertising-verification", "Advertiser verification", "Claim and decide verification (advertiser_review)."),
    ("advertising-campaigns", "Campaign review", "Claim and decide campaigns (ad_review)."),
    ("advertising-creatives", "Creative review", "Claim and decide creative versions, and appeals (ad_review)."),
    ("advertising-enforcement", "Enforcement", "Advertisers, campaigns and the sandbox rate, with step-up."),
    ("advertising-fraud", "Ad fraud signals", "Not available yet: no Gateway read exists."),
)


@views.privileged
def hub(request):
    refusal = sa.guard(request, sa.STAFF)
    if refusal is not None:
        return refusal
    if request.GET:
        return views.error_page(request, status=400)
    links = HUB_LINKS + ((("advertising-grants", "Advertising grants", "Administrators: grant and revoke Advertising "
                           "access."),) if request.admin_account["roles"] == ["administrator"] else ())
    return views._render(request, "staff_hub.html", {
        "title": "Advertising administration", "eyebrow": EYEBROW, "links": links,
        "summary": "Review, enforcement and access for Advertising. Live advertising, purchase and charging stay "
                   "closed; Advertising decides every action."})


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


SPECS = {"verification": VERIFICATION, "campaigns": CAMPAIGNS, "creatives": CREATIVES}

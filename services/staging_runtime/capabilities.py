"""The approved R1 staging capability policy (fail closed, one place).

Every capability is off unless it is named in KOLOVIBE_STAGING_CAPABILITIES, a comma-separated list
that must be exactly sorted, free of duplicates and made only of the names below. A service may carry
only the capabilities that apply to it; the configuration refuses anything else, so a flag copied to the
wrong service stops that service at start-up instead of widening it.

Routes are allowed by explicit (service, capability, method, path) rules. Nothing is derived from a
service's URL table, so a route added to a service stays closed in staging until a rule names it here;
`scripts/test_staging_capabilities.py` checks that every registered route is covered and that every rule
is reachable. Reviewer and administrative routes are `privileged`: they are additionally closed unless the
MFA capability (`KOLOVIBE_STAGING_PRIVILEGED=1`) is on, and the MFA, RBAC and audit checks that exist in
Identity and the Gateway stay the authority; this module only decides whether a route is reachable at all.

Only the Gateway and Identity may hold the privileged switch (PRIVILEGED_HOLDERS; the runtime refuses it anywhere
else), so only their rules may be marked `privileged`. A receiver's administrator door (Creators, Engagement, Business)
opens with its capability alone: its only callers are signed peers, the Gateway route in front of it is the
privileged-gated one, and the receiver rechecks the caller and role itself. Marking such a rule `privileged` would close
it forever (local control test D-07, 20 December 2026), so `_rules` refuses that.
"""

import re

# The services that may carry KOLOVIBE_STAGING_PRIVILEGED (staging_runtime.configure refuses it on any other).
PRIVILEGED_HOLDERS = frozenset({"gateway", "identity"})
SERVICES = ("gateway", "identity", "creators", "content", "engagement", "points", "moderation", "audit", "business")
CAPABILITIES = ("account_management", "analytics", "audit_read", "business", "comments", "engagement", "media",
                "moderation", "notifications", "points", "watch")
# E-09 (owner decision of 21 December 2026, "Add erasure-only workers"): capabilities that only a service's own queue
# worker and outbox dispatcher read. They open no route (no rule below names them), the Gateway never carries them,
# and they are not part of the Gateway-derived slice. `privacy_erasure` lets Business, Finance, Events and Advertising
# run a worker that accepts only Identity's privacy erasure and export requests, and a dispatcher that returns only the
# replies; every feature of those services stays closed.
WORKER_CAPABILITIES = ("privacy_erasure",)
PRIVACY_ERASURE_SERVICES = ("business", "finance", "events", "advertising")

# Which capabilities each service may carry. Creator onboarding keeps its own, older flag.
APPLICABLE = {
    "gateway": frozenset(CAPABILITIES),
    "identity": frozenset({"account_management", "comments", "moderation", "notifications"}),
    # account_management on Creators and Moderation runs only their erasure worker and dispatcher (Decision C); it
    # opens no route on either service. Only the reviewed erasure row turns it on (kolovibe_cluster.erasure_flag_table).
    "creators": frozenset({"media", "account_management", "comments", "notifications"}),
    "content": frozenset({"analytics", "engagement", "media", "moderation"}),
    "engagement": frozenset({"analytics", "comments", "engagement", "notifications", "points", "watch"}),
    "points": frozenset({"points"}),
    "moderation": frozenset({"moderation", "account_management", "comments"}),
    "audit": frozenset({"audit_read"}),
    # Dependency-ready Business slice: every route is still closed unless the single `business` capability is named.
    # `privacy_erasure` (E-09) runs only its erasure worker and dispatcher and opens no route.
    "business": frozenset({"business", "privacy_erasure"}),
    # Events (Phase 6 development), Advertising (Phase 7, live advertising unauthorized) and Finance (Phase 5 sandbox
    # ledger) carry only `privacy_erasure` (E-09): their erasure worker and dispatcher, and no route at all.
    "events": frozenset({"privacy_erasure"}),
    "advertising": frozenset({"privacy_erasure"}),
    "finance": frozenset({"privacy_erasure"}),
}

# Capabilities a service may carry only on its erasure processes, never as part of the Gateway-derived slice: the
# R1 rows of those API services leave them off.
ERASURE_ONLY = {"creators": frozenset({"account_management"}), "moderation": frozenset({"account_management"})}

# A capability cannot be on without the ones it needs (checked on the whole set, on every service).
REQUIRES = {
    "audit_read": frozenset({"account_management", "moderation"}),
    "notifications": frozenset({"account_management"}),
    "comments": frozenset({"account_management", "engagement", "moderation"}),
    "analytics": frozenset({"engagement", "media"}),
    "points": frozenset({"engagement"}),
    "watch": frozenset({"media", "points"}),
    "business": frozenset({"account_management"}),
}

# Peers the Gateway must be able to reach for each capability (its trusted-peers file must equal the union).
GATEWAY_PEERS = {
    "audit_read": frozenset({"audit", "identity"}),
    "account_management": frozenset({"identity"}),
    "analytics": frozenset({"content", "engagement"}),
    "engagement": frozenset({"engagement"}),
    "media": frozenset({"content"}),
    "moderation": frozenset({"content", "identity", "moderation"}),
    "notifications": frozenset({"identity"}),
    # Creator standing needs the creator onboarding flag; comment reports go to Moderation.
    "comments": frozenset({"content", "creators", "engagement", "identity", "moderation"}),
    "points": frozenset({"engagement", "points"}),
    "watch": frozenset({"content", "engagement"}),
    "business": frozenset({"business"}),
}

# Peers a receiver itself calls (its trusted-peers file) when it carries the capability.
RECEIVER_PEERS = {
    ("moderation", "moderation"): frozenset({"audit", "content"}),
    ("points", "points"): frozenset({"audit"}),
    ("moderation", "comments"): frozenset({"content", "engagement"}),
    # FP-NT: Identity's notification worker asks the owner of a fact who to tell; the owner asks Creators for a
    # creator's account (owner decision of 2 December 2026).
    ("identity", "notifications"): frozenset({"engagement"}),
    ("engagement", "notifications"): frozenset({"creators"}),
}

UUID = r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}"
OP = r"[a-z][a-z0-9-]{0,40}"
BUSINESS_PUBLIC_OPERATIONS = (
    "category_list", "public_search", "public_detail", "review_list_public",
)
BUSINESS_PRIVILEGED_OPERATIONS = (
    "category_put", "profile_decide", "profile_queue", "profile_revision", "registration_grant", "report_case",
    "report_decide", "report_queue", "reviewer_grant", "verification_case", "verification_claim",
    "verification_decide", "verification_queue",
)
BUSINESS_MEMBER_OPERATIONS = (
    "get_mine", "hours_replace", "inquiry_block", "inquiry_close_business", "inquiry_close_customer",
    "inquiry_confirm_business", "inquiry_confirm_customer", "inquiry_create", "inquiry_get_mine", "inquiry_inbox",
    "inquiry_inbox_get", "inquiry_list_mine", "inquiry_message_customer", "inquiry_reply", "list_mine", "listing_publish",
    "listing_status", "listing_unpublish", "member_leave", "member_list", "member_remove", "profile_edit", "profile_get",
    "profile_submit", "register", "report_create", "review_create", "review_edit_mine", "review_invite_create",
    "review_invite_revoke", "review_list_mine", "review_respond", "review_response_delete", "review_withdraw_mine",
    "staff_invitation_revoke", "staff_invite", "staff_redeem", "verification_respond", "verification_status",
    "verification_submit", "transfer_get", "transfer_offer", "transfer_accept", "transfer_cancel", "closure_get",
    "business_close", "business_reopen",
)
BUSINESS_OPERATIONS = BUSINESS_MEMBER_OPERATIONS + BUSINESS_PUBLIC_OPERATIONS
BUSINESS_OPERATION_PATTERN = r"(?:%s)" % "|".join(BUSINESS_OPERATIONS)
BUSINESS_PRIVILEGED_OPERATION_PATTERN = r"(?:%s)" % "|".join(BUSINESS_PRIVILEGED_OPERATIONS)


class Rule:
    __slots__ = ("service", "capability", "methods", "pattern", "privileged")

    def __init__(self, service, capability, methods, pattern, privileged=False):
        self.service, self.capability, self.privileged = service, capability, privileged
        self.methods = frozenset(methods.split())
        self.pattern = re.compile(pattern)


def _rules():
    r = []

    def add(service, capability, methods, *patterns, privileged=False):
        if privileged and service not in PRIVILEGED_HOLDERS:
            raise RuntimeError("Only the Gateway and Identity can hold the privileged switch")
        r.extend(Rule(service, capability, methods, p, privileged) for p in patterns)

    # ---- Gateway: the public mobile API -------------------------------------------------------------
    add("gateway", "account_management", "GET", r"/api/v1/app/compatibility", r"/api/v1/me/sessions",
        r"/api/v1/me/preferences", r"/api/v1/me/privacy-requests")
    add("gateway", "account_management", "POST", r"/api/v1/auth/verification/resend",
        r"/api/v1/auth/password/reset-request", r"/api/v1/auth/password/reset", r"/api/v1/me/reauthenticate",
        r"/api/v1/me/step-up", r"/api/v1/me/preferences", r"/api/v1/me/privacy-requests",
        r"/api/v1/auth/privacy-recovery",
        rf"/api/v1/me/privacy-requests/{UUID}/export")
    add("gateway", "account_management", "PATCH", r"/api/v1/me", r"/api/v1/me/password", r"/api/v1/me/preferences")
    add("gateway", "account_management", "DELETE", rf"/api/v1/me/sessions/{UUID}")
    add("gateway", "account_management", "GET POST", r"/api/v1/admin/moderator-invitations", privileged=True)
    add("gateway", "account_management", "POST", r"/api/v1/admin/accounts/lookup", privileged=True)
    # Decision C: privacy request review and account holds, administrator only (Identity checks the role).
    add("gateway", "account_management", "GET", r"/api/v1/admin/privacy-requests", privileged=True)
    add("gateway", "account_management", "POST",
        rf"/api/v1/admin/privacy-requests/{UUID}/(?:review|decline|approve-deletion|approve-access)",
        rf"/api/v1/admin/account-holds/{UUID}/release", privileged=True)
    add("gateway", "account_management", "GET POST", rf"/api/v1/admin/accounts/{UUID}/holds", privileged=True)
    add("gateway", "account_management", "POST", rf"/api/v1/admin/moderator-invitations/{UUID}/revoke",
        r"/api/v1/auth/moderator-invitations/(?:setup|complete)", privileged=True)
    # FP-NT: the account's own inbox, preferences and push devices; administrator controls need MFA (Identity decides).
    add("gateway", "notifications", "GET", r"/api/v1/me/notifications", r"/api/v1/me/notifications/unread-count",
        r"/api/v1/me/notification-preferences")
    add("gateway", "notifications", "GET DELETE", rf"/api/v1/me/notifications/{UUID}")
    add("gateway", "notifications", "POST", rf"/api/v1/me/notifications/{UUID}/read", r"/api/v1/me/notifications/read-all",
        r"/api/v1/me/devices")
    add("gateway", "notifications", "PUT", r"/api/v1/me/notification-preferences")
    add("gateway", "notifications", "DELETE", rf"/api/v1/me/devices/{UUID}")
    add("gateway", "notifications", "GET", r"/api/v1/admin/notifications/metrics", privileged=True)
    add("gateway", "notifications", "PUT", r"/api/v1/admin/notifications/(?:templates|channels)/[a-z][a-z0-9_]{0,79}",
        privileged=True)
    # FP-CM: comments, the creator's comment controls and the account's block list; the configuration is
    # administrator-only with MFA (Engagement decides, the Gateway supplies the live MFA state).
    add("gateway", "comments", "GET POST", rf"/api/v1/videos/{UUID}/comments", rf"/api/v1/comments/{UUID}/replies",
        r"/api/v1/me/blocks")
    add("gateway", "comments", "PATCH DELETE", rf"/api/v1/comments/{UUID}")
    add("gateway", "comments", "POST", rf"/api/v1/comments/{UUID}/(?:reports|appeals)")
    add("gateway", "comments", "PUT", rf"/api/v1/creators/me/videos/{UUID}/(?:comment-settings|pinned-comment)",
        r"/api/v1/creators/me/comment-settings")
    add("gateway", "comments", "GET", rf"/api/v1/creators/me/videos/{UUID}/comment-settings",
        r"/api/v1/creators/me/comment-settings")
    add("gateway", "comments", "GET", rf"/api/v1/creators/me/videos/{UUID}/held-comments")
    add("gateway", "comments", "POST", rf"/api/v1/creators/me/videos/{UUID}/held-comments/{UUID}/release")
    add("gateway", "comments", "DELETE", rf"/api/v1/creators/me/videos/{UUID}/comments/{UUID}", rf"/api/v1/me/blocks/{UUID}")
    add("gateway", "comments", "GET PUT", r"/api/v1/admin/comments/configuration", privileged=True)
    # CM-R-020: an assigned reviewer's comment case context; the author's standing is composed by the Gateway.
    add("gateway", "comments", "GET", rf"/api/v1/moderation/reports/{UUID}/comment-context", privileged=True)
    add("gateway", "media", "GET", r"/api/v1/creators/me", r"/api/v1/creators/me/videos",
        rf"/api/v1/creators/me/videos/{UUID}", rf"/api/v1/videos/{UUID}/playback", rf"/api/v1/videos/{UUID}/upload-status")
    add("gateway", "media", "PATCH", r"/api/v1/creators/me", rf"/api/v1/videos/{UUID}")
    add("gateway", "media", "DELETE", rf"/api/v1/videos/{UUID}")
    add("gateway", "media", "POST", r"/api/v1/videos", rf"/api/v1/videos/{UUID}/upload-intents", rf"/api/v1/videos/{UUID}/upload-status",
        rf"/api/v1/videos/{UUID}/(?:publish|unpublish)")
    # Decision F (D-8): a creator reads and appeals their own measures; administrators manage them.
    add("gateway", "media", "GET", r"/api/v1/creators/me/restrictions")
    add("gateway", "media", "POST", rf"/api/v1/creators/me/restrictions/{UUID}/appeals")
    add("gateway", "media", "GET POST", rf"/api/v1/admin/creators/{UUID}/restrictions", privileged=True)
    add("gateway", "media", "POST", rf"/api/v1/admin/creator-restrictions/{UUID}/lift",
        rf"/api/v1/admin/creator-restriction-appeals/{UUID}/decision", privileged=True)
    add("gateway", "media", "GET", r"/api/v1/admin/creator-restriction-appeals", privileged=True)
    add("gateway", "analytics", "GET", r"/api/v1/creators/me/analytics", rf"/api/v1/creators/me/videos/{UUID}/analytics")
    add("gateway", "engagement", "GET PUT DELETE", rf"/api/v1/videos/{UUID}/like", rf"/api/v1/creators/{UUID}/follow")
    add("gateway", "engagement", "GET", r"/api/v1/videos/following")
    add("gateway", "engagement", "POST", rf"/api/v1/videos/{UUID}/shares")
    # Owner decision SIM-02: app-link association files and the no-app store redirect for shared videos.
    add("gateway", "engagement", "GET", r"/\.well-known/apple-app-site-association", r"/\.well-known/assetlinks\.json",
        rf"/open/videos/{UUID}")
    add("gateway", "points", "GET", r"/api/v1/creators/me/points", r"/api/v1/creators/me/points/entries",
        rf"/api/v1/creators/me/points/entries/{UUID}")
    add("gateway", "points", "GET", r"/api/v1/admin/points/balances", rf"/api/v1/admin/points/accounts/{UUID}", privileged=True)
    add("gateway", "watch", "POST", rf"/api/v1/videos/{UUID}/watch-sessions", r"/api/v1/engagement/watch-events")
    add("gateway", "moderation", "GET", r"/api/v1/me/standing", r"/api/v1/me/reports", rf"/api/v1/me/reports/{UUID}",
        r"/api/v1/me/appeals", rf"/api/v1/me/appeals/{UUID}", rf"/api/v1/creators/me/videos/{UUID}/notice")
    add("gateway", "moderation", "POST", r"/api/v1/reports", rf"/api/v1/videos/{UUID}/appeals", r"/api/v1/copyright/reports", rf"/api/v1/videos/{UUID}/counter-notices")
    add("gateway", "moderation", "GET", r"/api/v1/creators/me/copyright")
    add("gateway", "moderation", "GET", r"/api/v1/moderation/(?:videos|reports|appeals|edits)", privileged=True)
    add("gateway", "moderation", "POST", rf"/api/v1/moderation/(?:videos|reports|appeals|edits)/{UUID}/decisions", privileged=True)
    add("gateway", "moderation", "GET", rf"/api/v1/moderation/(?:videos|reports|appeals|edits)/{UUID}",
        rf"/api/v1/moderation/previews/{UUID}", r"/api/v1/moderation/totals", r"/api/v1/engagement/fraud-holds", privileged=True)

    add("gateway", "moderation", "GET POST", r"/api/v1/admin/moderation/assignments(?:/summary)?", privileged=True)
    add("gateway", "moderation", "GET POST", r"/api/v1/admin/rights-holders", privileged=True)  # Decision E
    add("gateway", "moderation", "POST", rf"/api/v1/admin/rights-holders/{UUID}/revoke", privileged=True)

    add("gateway", "audit_read", "GET", r"/api/v1/admin/audit", privileged=True)
    add("audit", "audit_read", "POST", r"/internal/audit/read")
    # Mandate 3.4 (proposed contract): Identity's erasure recovery source after a restore; Audit lets only Identity in.
    add("audit", "audit_read", "POST", r"/internal/audit/erasure-recovery")

    # ---- Business: the approved-safe Gateway surface and exact internal operation allow-list ----------
    add("gateway", "business", "GET POST", r"/api/v1/me/businesses")
    add("gateway", "business", "GET", rf"/api/v1/me/businesses/{UUID}", r"/api/v1/me/inquiries",
        rf"/api/v1/me/reviews")
    add("gateway", "business", "GET", rf"/api/v1/me/businesses/{UUID}/members",
        rf"/api/v1/me/businesses/{UUID}/verification",
        rf"/api/v1/me/businesses/{UUID}/profile", rf"/api/v1/me/businesses/{UUID}/listing",
        rf"/api/v1/me/businesses/{UUID}/(?:transfer|closure)")
    add("gateway", "business", "POST", r"/api/v1/me/business-invitations/redeem",
        rf"/api/v1/me/businesses/{UUID}/members/invitations",
        rf"/api/v1/me/businesses/{UUID}/leave", rf"/api/v1/me/businesses/{UUID}/verification",
        rf"/api/v1/me/businesses/{UUID}/verification/evidence",
        rf"/api/v1/me/businesses/{UUID}/profile/submit",
        rf"/api/v1/me/businesses/{UUID}/listing/(?:publish|unpublish)",
        rf"/api/v1/me/businesses/{UUID}/transfer(?:/accept|/cancel)?",
        rf"/api/v1/me/businesses/{UUID}/closure(?:/reopen)?")
    add("gateway", "business", "DELETE", rf"/api/v1/me/businesses/{UUID}/members/invitations/{UUID}",
        rf"/api/v1/me/businesses/{UUID}/members/{UUID}")
    add("gateway", "business", "PATCH", rf"/api/v1/me/businesses/{UUID}/profile")
    add("gateway", "business", "PUT", rf"/api/v1/me/businesses/{UUID}/hours")
    add("gateway", "business", "GET", r"/api/v1/business-categories", r"/api/v1/businesses",
        rf"/api/v1/businesses/{UUID}")
    add("gateway", "business", "POST", rf"/api/v1/businesses/{UUID}/inquiries")
    add("gateway", "business", "GET", rf"/api/v1/me/inquiries/{UUID}",
        rf"/api/v1/me/businesses/{UUID}/inquiries(?:/{UUID})?")
    add("gateway", "business", "POST", rf"/api/v1/me/inquiries/{UUID}/(?:messages|close|confirm)",
        rf"/api/v1/me/businesses/{UUID}/inquiries/{UUID}/(?:messages|close|confirm|block)")
    add("gateway", "business", "GET POST", rf"/api/v1/businesses/{UUID}/reviews")
    add("gateway", "business", "PATCH DELETE", rf"/api/v1/me/reviews/{UUID}")
    add("gateway", "business", "PUT DELETE", rf"/api/v1/me/businesses/{UUID}/reviews/{UUID}/response")
    add("gateway", "business", "POST", rf"/api/v1/me/businesses/{UUID}/review-invitations",
        r"/api/v1/business-reports")
    add("gateway", "business", "DELETE", rf"/api/v1/me/businesses/{UUID}/review-invitations/{UUID}")
    add("gateway", "business", "PUT", rf"/api/v1/admin/business-registration-grants/{UUID}",
        r"/api/v1/admin/business-reviewer-grants", r"/api/v1/admin/business-categories/[a-z0-9][a-z0-9-]{0,79}",
        privileged=True)
    add("gateway", "business", "GET", r"/api/v1/moderation/business-(?:reports|profile-revisions|verifications)",
        rf"/api/v1/moderation/business-(?:reports|profile-revisions|verifications)/{UUID}", privileged=True)
    add("gateway", "business", "POST",
        rf"/api/v1/moderation/business-reports/{UUID}/decision",
        rf"/api/v1/moderation/business-profile-revisions/{UUID}/decision",
        rf"/api/v1/moderation/business-verifications/{UUID}/(?:claim|decision)", privileged=True)
    # The service's single dynamic dispatcher is restricted to the exact operations already declared above.
    # Ownership transfer, closure, suspension and any future operation stay closed until a reviewed rule names them.
    add("business", "business", "POST", rf"/internal/business/{BUSINESS_OPERATION_PATTERN}")
    # Gateway owns the privileged staging gate and attests MFA; Business independently rechecks its role and MFA.
    add("business", "business", "POST", rf"/internal/business/{BUSINESS_PRIVILEGED_OPERATION_PATTERN}")

    # ---- Identity (internal) ----------------------------------------------------------------------
    add("identity", "account_management", "POST", r"/internal/auth/account-lookup", privileged=True)
    add("identity", "account_management", "POST", r"/internal/auth/privacy-review", privileged=True)
    add("identity", "account_management", "POST", r"/internal/auth/moderator-invitations",
        r"/internal/auth/moderator-invitations/(?:setup|complete)", privileged=True)
    add("identity", "account_management", "POST",
        r"/internal/auth/(?:verification/resend|password/reset-request|password/reset|password/change|profile"
        r"|reauthenticate|step-up|step-up/consume|preferences|privacy-requests|privacy-recovery|sessions)")
    add("identity", "moderation", "POST", r"/internal/auth/standing")
    add("identity", "comments", "POST", r"/internal/auth/account-standing", privileged=True)
    add("identity", "notifications", "POST", r"/internal/auth/(?:notifications|notification-preferences|devices)")
    add("identity", "notifications", "POST", r"/internal/auth/notification-admin", privileged=True)

    # ---- Creators (internal): the own-profile read and edit behind `/api/v1/creators/me` ---------------
    add("creators", "media", "POST", r"/internal/creators/me")
    # The two onboarding operations the Gateway's media journey needs, as exact literals: the upload-eligibility
    # check (draft, upload intent, upload completion, publish) and the account-to-creator ownership lookup
    # (library, detail, edit, delete, publish/unpublish, upload status). invite/review/pending/submit/status/
    # standing stay behind the separate privileged creator-onboarding flag (KOLOVIBE_STAGING_CREATOR_ONBOARDING).
    add("creators", "media", "POST", r"/internal/creators/onboarding/eligibility",
        r"/internal/creators/onboarding/ownership", r"/internal/creators/onboarding/review_policy")
    # D-07: every comment by a viewer or creator composes the author's own creator standing through this exact
    # literal (the Gateway's `_creator_standing`); Creators answers only for the envelope's actor and role.
    add("creators", "comments", "POST", r"/internal/creators/onboarding/standing")

    # Decision F: enforcement reads and the creator's own measures travel with the media journey; the
    # administrator operations (issue, lift, list, appeal queue, decision) are reached only through the Gateway's
    # privileged admin routes.
    add("creators", "media", "POST", r"/internal/creators/restrictions/(?:mine|appeal|capabilities)")
    # The comment author's standing for an assigned reviewer (Gateway `comment-context`, privileged there); Creators
    # accepts only the Gateway and a moderator or administrator role.
    add("creators", "comments", "POST", r"/internal/creators/restrictions/standing")
    # FP-NT: a creator's account, for the notification-context reads of Engagement (and Content, Batch 5b).
    add("creators", "notifications", "POST", r"/internal/creators/notification-recipient")
    # Administrator operations: reached only through the privileged Gateway admin routes (MFA checked there); Creators
    # accepts only the Gateway and the administrator role (D-07).
    add("creators", "media", "POST", r"/internal/creators/restrictions/(?:issue|lift|list|appeals|decide)")

    # ---- Content (internal) -----------------------------------------------------------------------
    add("content", "engagement", "POST", r"/internal/videos/lookup")
    add("content", "media", "POST", rf"/internal/videos/media/{OP}")
    add("content", "analytics", "POST", rf"/internal/videos/analytics/{OP}")
    add("content", "moderation", "POST", rf"/internal/videos/moderation/{OP}")

    # ---- Engagement, Points, Moderation (internal) ---------------------------------------------------
    add("engagement", "engagement", "POST", r"/internal/likes", r"/internal/likes/status", r"/internal/follows",
        r"/internal/follows/membership", r"/internal/engagement/shares",
        r"/internal/engagement/(?:like-counts|play-counts|follower-count|trending)", r"/internal/engagement/fraud-holds")
    add("engagement", "comments", "POST", r"/internal/engagement/comments")
    # Moderation's one door into comments: report auto-hide (any signed-in reporter) and reviewer decisions. Engagement
    # accepts only Moderation's credential here (service_auth and the view), so the door needs no privileged switch.
    add("engagement", "comments", "POST", rf"/internal/moderation/comments/{UUID}")
    # FP-NT: Identity's signed recipient read for Engagement's own facts; no person's session is involved.
    add("engagement", "notifications", "POST", rf"/internal/engagement/notification-context/{UUID}")
    add("engagement", "analytics", "POST", r"/internal/engagement/analytics/(?:video|creator)")
    add("engagement", "watch", "POST", rf"/internal/engagement/watch/{OP}")
    add("points", "points", "POST", rf"/internal/points/{OP}", r"/internal/points/admin/(?:balances|account)")
    add("moderation", "moderation", "POST", rf"/internal/moderation/{OP}")
    # FP-CM: comment reports, the reviewer context, decisions and appeals; Moderation also checks the capability.
    add("moderation", "comments", "POST",
        r"/internal/moderation/comment_(?:report|reports|appeals|context|decision|appeal|appeal_decision)")
    add("moderation", "moderation", "POST", r"/internal/moderation/(?:review_queue|own_reports|own_report|own_appeals|own_appeal|video_decision|report_decision|appeal_decision|video_detail|report_detail|appeal_detail|fraud_scope|assignment_list|assignment_set|assignment_summary|copyright_report|counter_notice|copyright_status|edit_queue|edit_detail|edit_decision)")
    return tuple(r)


RULES = _rules()


def parse(value):
    """The validated capability set for one service's environment value; raises on any irregularity."""
    if value is None or value == "":
        return frozenset()
    names = value.split(",")
    if any(name not in CAPABILITIES + WORKER_CAPABILITIES for name in names):
        raise RuntimeError("Unknown staging capability")
    if names != sorted(set(names)):
        raise RuntimeError("Staging capabilities must be unique and sorted")
    return frozenset(names)


def check(service, caps, *, accounts, privileged):
    """Refuse a capability set that does not belong on this service or is missing what it depends on."""
    if service == "gateway" and "audit_read" in caps and (not accounts or not privileged):
        raise RuntimeError("Audit reads require accounts and MFA")
    if service not in APPLICABLE:
        raise RuntimeError("Unknown staging service")
    if caps - APPLICABLE[service]:
        raise RuntimeError("A staging capability does not apply to this service")
    if service == "gateway":
        # The Gateway is the one place the whole set is visible, so dependencies are enforced there; each
        # other service sees only its own slice of the set (see `slice_for`).
        for cap in caps:
            if REQUIRES.get(cap, frozenset()) - caps:
                raise RuntimeError("A staging capability is missing the capability it depends on")
    if caps & {"account_management", "moderation", "notifications"} and service in ("gateway", "identity") \
            and not accounts:
        raise RuntimeError("Account and moderation capabilities need the account capability")
    if "moderation" in caps and service in ("gateway", "identity") and not privileged:
        raise RuntimeError("The moderation capability needs privileged MFA sessions")


def slice_for(service, caps):
    """What a service should carry, given the Gateway's full set (used by tools, never by a service)."""
    return frozenset(caps) & (APPLICABLE[service] - ERASURE_ONLY.get(service, frozenset()))


def gateway_peers(caps, accounts):
    peers = {"content", "creators"} | ({"identity"} if accounts else set())
    for cap in caps:
        peers |= GATEWAY_PEERS[cap]
    return peers


def receiver_peers(service, caps):
    peers = set()
    for cap in caps:
        peers |= RECEIVER_PEERS.get((service, cap), frozenset())
    return peers


def trusted_peers(service, caps, *, accounts, privileged):
    """The exact keys of a service's trusted-peers file for its activation inputs (runtime and validator share it).

    Identity with privileged sessions delivers security audit to Audit, in the same file as the peers its capabilities
    call (notifications: Engagement), so the requirement is the union (local control test D-11).
    """
    if service == "gateway":
        return gateway_peers(caps, accounts)
    peers = receiver_peers(service, caps)
    if service == "identity" and privileged:
        peers.add("audit")
    return peers


def allowed(service, caps, method, path, *, privileged=False):
    """True if an enabled capability's explicit rule names this exact method and path."""
    for rule in RULES:
        if (rule.service == service and rule.capability in caps and method in rule.methods
                and (privileged or not rule.privileged) and rule.pattern.fullmatch(path)):
            return True
    return False

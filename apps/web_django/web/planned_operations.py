"""Console pages whose owning service has no staff read route yet, or only some (C2 consoles, #317).

Plain data, with no Django import, so `scripts/test_console_planned_operations.py` can check every operation listed
here against DOC-205 without a Django project: a listed operation must exist in the contract with the same method,
operationId, roles and grants, and must still carry the
`x-implementation` marker the entry names (`planned`, or `local` for a built route the page does not offer yet, with
the reason in the page's gaps). When an operation is built, that test fails
and the page must be rewritten to call it.

`operations` are the contract operations a page waits for. `reads` are the built (`local`) read operations a page
already calls through the Gateway (`web/event_views.py`); the test checks those too, and fails when a page still lists
a built read as something it waits for. A page with no `reads` is served by `planned_views`: it shows
"not available", names the planned operations and the grants they need, and makes no Gateway call. Nothing here
decides or stores financial data.
"""

FINANCE_GRANTS = ("Each read will need a Finance-owned grant (DR-FIN-41). Grants exist now (PR #467): administrators "
                  "request and decide them on the Finance grants pages, two administrators per change with Identity "
                  "step-up (DEC-P2-30 P6). Holding a grant does not open this page until its read is built.")

FINANCE_PAGES = (
    ("finance-journals", "Ledger journals"),
    ("finance-allocation-runs", "Allocation runs and holds"),
    ("finance-reconciliation", "Sandbox payment reconciliation"),
)

# Built Finance pages (web/finance_views.py, audit WC-02): the DOC-205 operations each calls through the Gateway's
# `finance` routes. `scripts/test_console_planned_operations.py` checks them against DOC-205 and the Gateway route
# table like the planned ones. Writes need Identity step-up for Finance's action digest, obtained per write.
FINANCE_BUILT = {
    "finance-grants": (
        ("GET", "/admin/finance/grants", "p2_get_admin_finance_grants", "administrator", "local"),
        ("POST", "/admin/finance/grants", "p2_post_admin_finance_grants", "administrator and step-up", "local"),
    ),
    "finance-grant-changes": (
        ("GET", "/admin/finance/grant-changes", "p2_get_admin_finance_grant_changes", "administrator", "local"),
        ("POST", "/admin/finance/grant-changes/{id}/decision", "p2_post_admin_finance_grant_changes_id_decision",
         "administrator and step-up", "local"),
    ),
    "finance-periods": (
        ("GET", "/admin/finance/periods", "p2_get_admin_finance_periods",
         "fin_preparer, fin_approver or fin_auditor", "local"),
        ("POST", "/admin/finance/periods/{id}/close-request", "p2_post_admin_finance_periods_id_close_request",
         "fin_preparer and step-up", "local"),
        ("POST", "/admin/finance/periods/{id}/close-approval", "p2_post_admin_finance_periods_id_close_approval",
         "fin_approver and step-up", "local"),
    ),
}

PAGES = {
    "finance-journals": {
        "title": "Ledger journals",
        "eyebrow": "Finance · sandbox book",
        "roles": ("administrator",),
        "summary": ("The posted journals of the sandbox book, with their postings, read-only. Finance's ledger "
                    "already records them (append-only, hash-chained); no staff read of them exists."),
        "links": (),
        "operations": (
            ("GET", "/admin/finance/audit/ledger-verification", "p2_get_admin_finance_audit_ledger_verification",
             "fin_auditor", "planned"),
        ),
        "gaps": ("DOC-205 has no journal list or journal detail operation. A contract change (a reviewed DOC-205 "
                 "operation for `fin_auditor`) is needed before Finance and the Gateway can expose one.",
                 FINANCE_GRANTS),
    },
    "finance-allocation-runs": {
        "title": "Allocation runs and holds",
        "eyebrow": "Finance · sandbox book",
        "roles": ("administrator",),
        "summary": ("Allocation runs, the policy version each used, and the 30-day hold on new allocations "
                    "(owner ruling O11, sandbox value). Approving or rejecting a run is not part of this page."),
        "links": (),
        "operations": (
            ("GET", "/admin/finance/allocation-runs", "p2_get_admin_finance_allocation_runs",
             "fin_approver or fin_auditor", "planned"),
            ("GET", "/admin/finance/allocation-runs/{id}", "p2_get_admin_finance_allocation_runs_id",
             "fin_approver or fin_auditor", "planned"),
            ("GET", "/admin/finance/holds", "p2_get_admin_finance_holds",
             "fin_fraud, fin_preparer, fin_approver or fin_auditor", "planned"),
        ),
        "gaps": ("Finance has no staff read route for allocation runs or holds.", FINANCE_GRANTS),
    },
    "finance-reconciliation": {
        "title": "Sandbox payment reconciliation",
        "eyebrow": "Finance · sandbox book",
        "roles": ("administrator",),
        "summary": ("The status of sandbox payment reconciliation and its open exceptions. Finance already runs "
                    "sandbox reconciliation internally; no staff read of its runs or exceptions exists. Raw provider "
                    "data and full payment details are never shown here."),
        "links": (),
        "operations": (
            ("GET", "/admin/finance/reconciliation/exceptions", "p2_get_admin_finance_reconciliation_exceptions",
             "fin_reconciler, fin_preparer, fin_approver or fin_auditor", "planned"),
            ("GET", "/admin/finance/reconciliation/exceptions/{id}",
             "p2_get_admin_finance_reconciliation_exceptions_id",
             "fin_reconciler, fin_preparer, fin_approver or fin_auditor", "planned"),
        ),
        "gaps": ("Finance has no staff read route for reconciliation runs or exceptions, and DOC-205 has no "
                 "operation for the status of a reconciliation run (only its exceptions).", FINANCE_GRANTS),
    },
    "events-refunds": {
        "title": "Refund review",
        "eyebrow": "Events · review queue",
        "roles": ("moderator", "administrator"),
        "summary": ("Buyer refund requests waiting for staff review, oldest first. Finance settles every refund; the "
                    "console never moves money. Claiming and deciding a request are not part of this page yet."),
        "links": (("events-ticket-revocation", "Ticket revocation"),),
        "reads": (
            ("GET", "/admin/refunds", "p2_get_admin_refunds", "refund_review", "local"),
            ("GET", "/admin/refunds/{id}", "p2_get_admin_refunds_id", "refund_review", "local"),
        ),
        "operations": (),
        "gaps": ("The console has no claim or decision form yet (audit WC-04). The routes are built "
                 "(p2_post_admin_refunds_id_claim and p2_post_admin_refunds_id_decision): Identity issues their "
                 "step-up proof and the Gateway consumes and attests it for Events (PR #455).",
                 "Each read needs an active Events `refund_review` grant, checked by Events."),
    },
    "events-ticket-revocation": {
        "title": "Ticket revocation",
        "eyebrow": "Events · enforcement",
        "roles": ("moderator", "administrator"),
        "summary": ("Revoke one issued ticket, so that its next scan answers revoked. Revocation starts no refund. "
                    "Events and the Gateway have the route (#320), with the Events step-up proof the Gateway attests "
                    "(PR #455), but the console offers no revocation form yet. You can open a ticket by its ID to see "
                    "its state and the version a revocation would name."),
        "links": (("events-refunds", "Refund review"),),
        "reads": (
            ("GET", "/admin/tickets/{id}", "p2_get_admin_tickets_id", "fraud_review", "local"),
        ),
        "operations": (
            ("POST", "/admin/tickets/{id}/revoke", "p2_post_admin_tickets_id_revoke", "fraud_review and step-up",
             "local"),
        ),
        "gaps": ("The console has no revocation form yet (audit WC-04). Revocation needs a fresh Identity step-up "
                 "proof for p2_post_admin_tickets_id_revoke, which the Gateway consumes and attests for Events "
                 "(PR #455).",
                 "The reason codes come from the Events enforcement vocabulary, which is Events policy "
                 "configuration the console does not read yet.",
                 "Each ticket read and each revocation needs an active Events `fraud_review` grant covering the "
                 "ticket's organizer, checked by Events."),
    },
    "advertising-fraud": {
        "title": "Ad fraud signals",
        "eyebrow": "Advertising · invalid traffic",
        "roles": ("moderator", "administrator"),
        "summary": ("Fraud signals and invalid-traffic alerts on ad impressions and clicks, for review. Claiming and "
                    "deciding a signal are not part of this page yet."),
        "links": (),
        "operations": (),
        # Audit BE-26: built and routed; listed in GATEWAY_GAPS (WC-06) until this page calls them.
        "reads": (
            ("GET", "/admin/ad-fraud", "p2_get_admin_ad_fraud", "ad_fraud", "local"),
            ("GET", "/admin/ad-fraud/{id}", "p2_get_admin_ad_fraud_id", "ad_fraud", "local"),
        ),
        "gaps": ("The Gateway serves the signal queue and case reads locally (audit BE-26); this page does not call "
                 "them yet.",
                 "Each read needs an active Advertising `ad_fraud` grant, checked by Advertising."),
    },
}

# Gateway admin routes (services/gateway/service/routes/*.py) that no console page calls yet, each with the audit
# finding that tracks it. `scripts/test_console_planned_operations.py` fails when the Gateway routes an `admin/*` path
# that no console module calls and this list does not name, and when a path listed here is no longer routed or is now
# called, so the list cannot silently go stale. Paths use `{}` for every path parameter.
GATEWAY_GAPS = {
    # WC-04: refund claim and decision, ticket revocation (Events step-up attested by the Gateway since PR #455).
    "/admin/refunds/{}/claim": "WC-04", "/admin/refunds/{}/decision": "WC-04", "/admin/tickets/{}/revoke": "WC-04",
    # WC-05: Events administration.
    "/admin/event-grants": "WC-05", "/admin/event-grants/{}": "WC-05",
    "/admin/organizers/verification": "WC-05", "/admin/organizers/verification/{}": "WC-05",
    "/admin/organizers/verification/{}/claim": "WC-05", "/admin/organizers/verification/{}/decision": "WC-05",
    "/admin/organizers/{}/restrict": "WC-05", "/admin/organizers/{}/suspend": "WC-05",
    "/admin/organizers/{}/restore": "WC-05",
    "/admin/events/review": "WC-05", "/admin/events/review/{}": "WC-05", "/admin/events/review/{}/claim": "WC-05",
    "/admin/events/review/{}/decision": "WC-05",
    "/admin/events/{}/suspend": "WC-05", "/admin/events/{}/restore": "WC-05", "/admin/events/{}/cancel": "WC-05",
    # WC-06: Advertising review.
    "/admin/ad-grants": "WC-06", "/admin/ad-grants/{}": "WC-06",
    "/admin/advertisers/verification": "WC-06", "/admin/advertisers/verification/{}": "WC-06",
    "/admin/advertisers/verification/{}/claim": "WC-06", "/admin/advertisers/verification/{}/decision": "WC-06",
    "/admin/advertisers/{}/suspend": "WC-06", "/admin/advertisers/{}/restore": "WC-06",
    "/admin/campaigns/review": "WC-06", "/admin/campaigns/review/{}": "WC-06",
    "/admin/campaigns/review/{}/claim": "WC-06", "/admin/campaigns/review/{}/decision": "WC-06",
    "/admin/creatives/review": "WC-06", "/admin/creatives/review/{}": "WC-06",
    "/admin/creatives/review/{}/claim": "WC-06", "/admin/creatives/review/{}/decision": "WC-06",
    # WC-06 (PR #471): campaign enforcement and creative appeal decisions, with Identity step-up.
    "/admin/campaigns/{}/rate": "WC-06", "/admin/campaigns/{}/suspend": "WC-06", "/admin/campaigns/{}/restore": "WC-06",
    "/admin/creatives/appeals/{}/decision": "WC-06",
    # WC-06 (audit BE-26): the invalid-traffic signal queue and case reads.
    "/admin/ad-fraud": "WC-06", "/admin/ad-fraud/{}": "WC-06",
    # WC-04 (PR #472): ticket dispute queue, claim and decision, with Identity step-up.
    "/admin/disputes": "WC-04", "/admin/disputes/{}": "WC-04", "/admin/disputes/{}/claim": "WC-04",
    "/admin/disputes/{}/decision": "WC-04",
    # WC-07: notification administration.
    "/admin/notifications/metrics": "WC-07", "/admin/notifications/templates/{}": "WC-07",
    "/admin/notifications/channels/{}": "WC-07",
    # Comment configuration (FP-CM): an administrator route with no console page; not named in audit 03.
    "/admin/comments/configuration": "no finding yet",
}

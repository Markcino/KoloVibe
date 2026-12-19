"""Console pages whose owning service has no staff read route yet, or only some (C2 consoles, #317).

Plain data, with no Django import, so `scripts/test_console_planned_operations.py` can check every operation listed
here against DOC-205 without a Django project: a listed operation must exist in the contract with the same method,
operationId, roles and grants, and must still carry the
`x-implementation` marker the entry names (`planned`, or `local` for a built route that still cannot succeed, with
the reason in the page's gaps). When an operation is built, that test fails
and the page must be rewritten to call it.

`operations` are the contract operations a page waits for. `reads` are the built (`local`) read operations a page
already calls through the Gateway (`web/event_views.py`); the test checks those too, and fails when a page still lists
a built read as something it waits for. A page with no `reads` is served by `planned_views`: it shows
"not available", names the planned operations and the grants they need, and makes no Gateway call. Nothing here
decides or stores financial data.
"""

FINANCE_GRANTS = ("Finance-owned grants (DR-FIN-41); no Finance grant store exists yet, and grant assignment needs "
                  "two administrators (DR-FIN-06, P6), which the owner has not yet decided. Until then nobody can hold "
                  "a grant, so these reads stay closed.")

FINANCE_PAGES = (
    ("finance-journals", "Ledger journals"),
    ("finance-allocation-runs", "Allocation runs and holds"),
    ("finance-reconciliation", "Sandbox payment reconciliation"),
)

PAGES = {
    "finance": {
        "title": "Finance",
        "eyebrow": "Finance · sandbox book",
        "roles": ("administrator",),
        "summary": ("Read-only Finance pages for staff who hold a Finance grant. Finance keeps the only monetary "
                    "ledger, and the sandbox book holds no real money. Approvals, releases, adjustments and grant "
                    "changes are not part of the console yet."),
        "links": FINANCE_PAGES,
        "operations": (),
        "gaps": (FINANCE_GRANTS,
                 "The Gateway `finance` capability is closed and routes no `/admin/finance/*` operation."),
    },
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
        "gaps": ("Claiming and deciding a refund (p2_post_admin_refunds_id_claim and p2_post_admin_refunds_id_decision) "
                 "need a step-up proof that the Gateway does not attest for Events yet, so Events refuses them with "
                 "403 step_up_required and this page offers no form.",
                 "Each read needs an active Events `refund_review` grant, checked by Events."),
    },
    "events-ticket-revocation": {
        "title": "Ticket revocation",
        "eyebrow": "Events · enforcement",
        "roles": ("moderator", "administrator"),
        "summary": ("Revoke one issued ticket, so that its next scan answers revoked. Revocation starts no refund. "
                    "Events and the Gateway already have the route (#320); it cannot succeed yet, so the console "
                    "offers no form. You can open a ticket by its ID to see its state and the version a revocation "
                    "would name."),
        "links": (("events-refunds", "Refund review"),),
        "reads": (
            ("GET", "/admin/tickets/{id}", "p2_get_admin_tickets_id", "fraud_review", "local"),
        ),
        "operations": (
            ("POST", "/admin/tickets/{id}/revoke", "p2_post_admin_tickets_id_revoke", "fraud_review and step-up",
             "local"),
        ),
        "gaps": ("Step-up: the Gateway attests no Events step-up proof yet, so Events refuses every revocation with "
                 "403 step_up_required.",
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
        "operations": (
            ("GET", "/admin/ad-fraud", "p2_get_admin_ad_fraud", "ad_fraud", "planned"),
            ("GET", "/admin/ad-fraud/{id}", "p2_get_admin_ad_fraud_id", "ad_fraud", "planned"),
        ),
        "gaps": ("Advertising fraud signals (#322, PR #449) are not merged, and no Gateway route reads them.",
                 "Each read needs an active Advertising `ad_fraud` grant, checked by Advertising."),
    },
}

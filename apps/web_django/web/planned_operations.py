"""Console pages whose owning service has no staff read route yet (C2 consoles, #317).

Plain data, with no Django import, so `scripts/test_console_planned_operations.py` can check every operation listed
here against DOC-205 without a Django project: a listed operation must exist in the contract with the same method,
operationId, roles and grants, and must still be marked `planned` there. When an operation is built, that test fails
and the page must be rewritten to call it.

Each page shows "not available", names the planned contract operations and the grants they need, and makes no
Gateway call. Nothing here reads, decides or stores financial data.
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
             "fin_auditor"),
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
             "fin_approver or fin_auditor"),
            ("GET", "/admin/finance/allocation-runs/{id}", "p2_get_admin_finance_allocation_runs_id",
             "fin_approver or fin_auditor"),
            ("GET", "/admin/finance/holds", "p2_get_admin_finance_holds",
             "fin_fraud, fin_preparer, fin_approver or fin_auditor"),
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
             "fin_reconciler, fin_preparer, fin_approver or fin_auditor"),
            ("GET", "/admin/finance/reconciliation/exceptions/{id}",
             "p2_get_admin_finance_reconciliation_exceptions_id",
             "fin_reconciler, fin_preparer, fin_approver or fin_auditor"),
        ),
        "gaps": ("Finance has no staff read route for reconciliation runs or exceptions, and DOC-205 has no "
                 "operation for the status of a reconciliation run (only its exceptions).", FINANCE_GRANTS),
    },
}

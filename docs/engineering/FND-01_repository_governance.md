# FND-01 — Repository governance

Status: owner-declared complete on 1 November 2026 for the governance
deliverable. Server-side enforcement was applied and verified on 5 December
2026. Non-destructive pull-request enforcement evidence is still being
collected under #142; keep the issue open until its written acceptance
criteria pass.

## Ownership and review model

Mark Allen Gbalazeh (`@Markcino`) is KoloVibe's sole developer and repository
owner. Engineering, database, security and operations roles describe his
responsibilities, not additional people.

All changes go through pull requests with documented owner self-review,
mandatory current CI, and resolved conversations. Required approving reviews
are zero. Code-owner approval, latest-push approval, and stale-approval
dismissal and extra approval for unattributed changes are disabled.
CODEOWNERS records responsibility; it does not require an additional
reviewer. The documented solo-developer workflow is not a waiver of
independent security assurance or any other acceptance gate.

## Canonical policy

`.github/branch-protection/main.json` is the canonical complete payload for
the existing repository ruleset `26202507` (not the classic branch-protection
API). It targets the active default-branch ruleset and requires:

- Pull requests; zero approving reviews and no CODEOWNERS or latest-push
  approval requirement; no extra approval for unattributed changes.
- Strict/up-to-date status checks for the exact 16 current pull-request
  CI contexts, all from GitHub Actions app ID `15368`.
- Resolved review conversations.
- Enforcement for administrators with no bypass actors.
- The existing deletion and non-fast-forward protections, unchanged.

The rule payload and local regression test are reconciled to
`.github/workflows/ci_cd.yml`. The required set includes Django services,
Flutter, security/SBOM, osv-scan, disposable RabbitMQ broker verification,
shared/media/web image build and scan, and the eight service image scan jobs.
It excludes manual-only, publish-only, and third-party GitGuardian jobs.
See the exact names and source evidence in
[`R1_Main_Ruleset_Plan_2026-11-27.md`](../operations/R1_Main_Ruleset_Plan_2026-11-27.md).

## Live baseline and current evidence

The authenticated pre-change readback showed ruleset `26202507` active on
`~DEFAULT_BRANCH`, with no bypass actors and only `deletion` and
`non_fast_forward`. The classic `branches/main/protection` endpoint returned
404. Main CI run
[47545571695](https://github.com/Markcino/KoloVibe/actions/runs/47545571695)
passed on `dd5f0606939184b2d686512890515045e4fd3651`; its check-suite
confirmed the 16 intended contexts with app ID `15368`. This CI run proves
the source contexts exist and pass on that commit; it is not itself ruleset
enforcement evidence.

At 17:24 UTC on 5 December 2026, the full canonical payload was applied to
that existing ruleset and immediately read back. The effective branch-rules
API confirmed all four rules; zero required approving reviews; no CODEOWNERS,
last-push, or unattributed-change extra approval; resolved conversations;
strict checks; exact equality of the 16 contexts and app IDs; and preserved
deletion/non-fast-forward restrictions. Readback returned an empty bypass
list and `current_user_can_bypass: never`. The ruleset is active for
`~DEFAULT_BRANCH`, so administrator enforcement is effective. See the
[operations plan](../operations/R1_Main_Ruleset_Plan_2026-11-27.md) for the
exact contexts and evidence. Draft PR #401 run 47548045010 passed all 16
required contexts on head `a15c052f5ef89fb5e142c03c30f2d90099b40e4e`.
A safe pending-check merge attempt against draft PR #401 was rejected with
HTTP 405 while required checks were pending. A failing-status rejection test
was **NOT RUN**; #142 remains open.

## Safe application and verification

The full payload was applied only after the config, focused tests and docs
were committed and locally verified. The API accepted the committed ruleset
schema; the subsequent ruleset and effective branch-rule reads matched the
canonical policy exactly. The repository-rulesets schema and evidence are
documented in the [operations plan](../operations/R1_Main_Ruleset_Plan_2026-11-27.md).

Never use an emergency bypass, change enforcement to `evaluate` or
`disabled`, remove an existing protection, or push directly to `main`.
There is no weaker rollback payload; restore only the complete canonical
ruleset from `.github/branch-protection/main.json`. Do not test deletion,
force push, or non-fast-forward behavior destructively.

## Non-destructive acceptance

On documentation-only PR #401, while the PR was temporarily marked ready and
required checks were pending, its merge API attempt returned HTTP 405
(`Repository rule violations found`: 15 of 16 required checks had not
succeeded; 8 were expected). The PR was immediately returned to draft and
remains open. A failing-status rejection proof was **NOT RUN**; no CI failure
was manufactured. Keep #142 open unless its written acceptance criteria are
fully met. Review-rule, thread-resolution and bypass settings were verified
by effective readback.

## References

- [GitHub REST API endpoints for rules](https://docs.github.com/en/rest/repos/rules)
- Stage 3 current status (removed 20 December 2026; in Git history at `b8d2fd9`)
- [Issue #142](https://github.com/Markcino/KoloVibe/issues/142)

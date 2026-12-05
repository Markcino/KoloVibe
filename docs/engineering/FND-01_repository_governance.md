# FND-01 — Repository governance

Status: owner-declared complete on 1 November 2026 for the governance
deliverable. Server-side enforcement and the #142 acceptance exercise were
still outstanding at the 5 December 2026 baseline; do not treat the owner
declaration as evidence that GitHub protection is active.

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

The authenticated 5 December 2026 pre-change readback showed ruleset
`26202507` active on `~DEFAULT_BRANCH`, with no bypass actors and only
`deletion` and `non_fast_forward`. The classic
`branches/main/protection` endpoint returned 404. Main CI run
[47545571695](https://github.com/Markcino/KoloVibe/actions/runs/47545571695)
passed on `dd5f0606939184b2d686512890515045e4fd3651`; its check-suite
confirmed the 16 intended contexts with app ID `15368`. This CI run proves
the source contexts exist and pass on that commit; it is not itself ruleset
enforcement evidence.

As of this revision, the proposed canonical payload has not yet been
confirmed by a post-application readback. Record the verified effective
settings and any acceptance-exercise limitations in this document and
[`Stage3_Current_Status.md`](Stage3_Current_Status.md) after applying it.
Keep #142 open if any written acceptance criterion remains unmet.

## Safe application and verification

After config, focused tests and docs are committed and locally verified, an
authorized administrator may apply the full payload to existing ruleset ID
`26202507` with `gh api --method PUT`. Immediately read back that ruleset and
`GET /repos/Markcino/KoloVibe/rules/branches/main`. Verify all listed
controls, exact status contexts, active enforcement, and an empty bypass
list. The repository-rulesets schema and command are documented in the
[operations plan](../operations/R1_Main_Ruleset_Plan_2026-11-27.md).

Never use an emergency bypass, change enforcement to `evaluate` or
`disabled`, remove an existing protection, or push directly to `main`.
There is no weaker rollback payload; restore only the complete canonical
ruleset from `.github/branch-protection/main.json`. Do not test deletion,
force push, or non-fast-forward behavior destructively.

## Non-destructive acceptance

Use a documentation-only pull request to verify the configured contexts.
If a required check is pending and the pull request is not a draft, an
attempted merge may be used to confirm the API rejects it for pending
checks. Never attempt an actual update to `main`; never manufacture a
failing CI status. If a safe pending-check proof is unavailable, record it as
**NOT RUN** and keep #142 open. Review-rule, thread-resolution, and bypass
settings must be verified by effective readback; configuration is not
substituted for unperformed behavioral evidence.

## References

- [GitHub REST API endpoints for rules](https://docs.github.com/en/rest/repos/rules)
- [Stage 3 current status](Stage3_Current_Status.md)
- [Issue #142](https://github.com/Markcino/KoloVibe/issues/142)

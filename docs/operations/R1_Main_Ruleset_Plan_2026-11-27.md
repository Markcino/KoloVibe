# Main branch ruleset: solo-developer workflow (#142)

**Updated 5 December 2026.** The ruleset payload is maintained in
`.github/branch-protection/main.json`; this dated operations record documents
its source, exact required contexts, safe application and evidence. The
corresponding policy copy is
[`R1_Main_Ruleset_2026-11-27.json`](R1_Main_Ruleset_2026-11-27.json).

## Governance

KoloVibe has one developer and owner. Every change must use a pull request,
but the author is not required to obtain another person's approval:
`required_approving_review_count` is `0`, code-owner approval is disabled, and
latest-push and unattributed-change extra approval are disabled. Resolved
review conversations are required. The existing merge methods are retained.
`CODEOWNERS` records ownership; it does not create an additional reviewer.
Self-review and AI assistance are not independent security assurance and do
not waive other assurance gates.

The active repository ruleset targets `~DEFAULT_BRANCH`. Keep its existing
`deletion` and `non_fast_forward` rules, require the full CI set below, require
the branch to be up to date, and leave the bypass-actor list empty. The
ruleset applies to administrators; do not introduce bypass actors or weaken
the rules for an emergency. Any remediation must preserve the complete
protection set.

## Required pull-request checks

The names and GitHub Actions integration ID were verified against workflow
`.github/workflows/ci_cd.yml` and successful main run
[47545571695](https://github.com/Markcino/KoloVibe/actions/runs/47545571695)
for `dd5f0606939184b2d686512890515045e4fd3651`. Its check-suite reported
these 16 contexts as successful, each from app ID `15368`:

1. Django services and reproducibility
2. Disposable RabbitMQ broker verification
3. Security scans and SBOM
4. Flutter static and widget tests
5. Python and Flutter dependency advisories / osv-scan
6. Build and scan shared service image
7. Build and scan media worker image
8. Build and scan staging web image
9. Image build and security / audit
10. Image build and security / content
11. Image build and security / creators
12. Image build and security / engagement
13. Image build and security / gateway
14. Image build and security / identity
15. Image build and security / moderation
16. Image build and security / points

Do not require the manual-only validation/security jobs, image publication,
or third-party GitGuardian checks. These are not required pull-request
contexts. When a job is renamed or added, update policy and its regression
test together.

## Live baseline observed before activation

On 5 December 2026, authenticated readback of ruleset `26202507` showed it
active against `~DEFAULT_BRANCH`, with no bypass actors and only `deletion`
and `non_fast_forward`. The classic
`GET /repos/Markcino/KoloVibe/branches/main/protection` endpoint returned 404
(`Branch not protected`). The updated payload is intended to reconcile that
live state with the policy above without removing either existing rule.

## Application and effective readback — 5 December 2026

After the payload and regression tests were committed and locally verified,
the complete configuration was applied to existing ruleset `26202507`. The
repository-rulesets API accepted the payload using API version `2026-03-10`.
Immediate readback and `GET /repos/Markcino/KoloVibe/rules/branches/main`
confirmed:

- Ruleset remains `active`, targets `~DEFAULT_BRANCH`, and has
  `bypass_actors: []` with `current_user_can_bypass: never`.
- Effective rules are exactly `deletion`, `non_fast_forward`, `pull_request`,
  and `required_status_checks`; deletion and non-fast-forward are preserved.
- Pull requests are required; required approvals are zero; code-owner,
  latest-push and unattributed-change extra approvals are false; review-thread
  resolution is true; the preexisting merge methods remain unchanged.
- Strict status checks are enabled and the 16 configured context/integration
  pairs match the effective branch rules exactly (app ID `15368`).
- The classic branch-protection endpoint remains 404; the active repository
  ruleset is the effective protection source.

The verified local regression command was
`python -m unittest scripts.test_ci_cd` from the authorized worktree (18 tests,
PASS). Main CI run
47545571695 passed on `dd5f0606939184b2d686512890515045e4fd3651` and confirmed
the exact required contexts are present and successful.

At 17:27 UTC, documentation-only draft PR #401 ran workflow 47547890498.
While the run was active with required contexts pending, the PR was
temporarily marked ready and a merge API attempt returned HTTP 405:
`Repository rule violations found; 15 of 16 required status checks have not
succeeded: 8 expected.` The PR was immediately returned to draft and remains
open. The pending-check rejection is verified. A separate failing-status
rejection test was **NOT RUN**; no CI failure was introduced. Keep #142 open.

The completed pull-request workflow 47548045010 passed all 16 required
contexts on head `a15c052f5ef89fb5e142c03c30f2d90099b40e4e`. The four
manual-only jobs and publish-only image job were skipped by design; all eight
service-image scans passed. GitGuardian passed but remains excluded from the
required set.

## API schema

The payload uses the repository-rulesets REST API, not the legacy classic
branch-protection payload format. Its rule types and parameter fields follow
the official
[REST API endpoints for rules](https://docs.github.com/en/rest/repos/rules)
schema:

- `pull_request`: required review count, stale-review behavior, code-owner
  review, last-push approval, and required thread resolution.
- `required_status_checks`: strict up-to-date policy and required check
  contexts with integration IDs.
- `deletion` and `non_fast_forward`: existing protection retained.

The payload is repository ruleset ID `26202507`'s complete configuration.
Only update that ID; do not create another ruleset or edit branch protection.

## Apply and verify

The operation above used this authenticated update against the existing
ruleset:

```sh
gh api --hostname github.com --method PUT \
  repos/Markcino/KoloVibe/rulesets/26202507 \
  --input .github/branch-protection/main.json
```

The ruleset and effective branch rules were immediately read back:

```sh
gh api --hostname github.com repos/Markcino/KoloVibe/rulesets/26202507
gh api --hostname github.com repos/Markcino/KoloVibe/rules/branches/main
```

Verify the ruleset remains `active`, targets `~DEFAULT_BRANCH`, has an empty
`bypass_actors` list, and contains exactly `deletion`, `non_fast_forward`,
`pull_request`, and `required_status_checks`. Confirm zero approving reviews,
no CODEOWNERS, last-push, or unattributed-change extra approval; resolved
conversations; the original merge-method set; strict required checks; and
exact equality between the 16 configured contexts and the current workflow
contexts. Also confirm each status context maps to GitHub Actions app ID
`15368`. A failed or partial readback is a blocker: stop and do not weaken the
policy to make it pass.

## Non-destructive acceptance evidence

- Confirm a documentation-only pull request receives all 16 required
  contexts. PR #401 received all 16; workflow 47548045010 passed them on
  head `a15c052f5ef89fb5e142c03c30f2d90099b40e4e`.
- The pending-check test passed: the PR API rejected merge with HTTP 405
  while required jobs were running. It was restored to draft; no merge or
  update to `main` was attempted.
- Failing-status rejection was **NOT RUN**. Do not manufacture a failed CI
  job or bypass a rule. Keep #142 open while required written acceptance
  evidence remains outstanding.
- Verify the review rule configuration and resolved-conversation setting by
  readback. Do not invent an extra reviewer for the solo-developer workflow.
- Do not test deletion, force-push, or non-fast-forward behavior destructively.
- Keep #142 open unless every written acceptance criterion, including any
  enforcement evidence it requires, genuinely passes.

## Rollback boundary

There is no approved rollback that removes pull-request, status-check,
conversation-resolution, deletion, or non-fast-forward protections, disables
the ruleset, or adds bypass. The obsolete rollback payload has been removed.
Repair a malformed policy by restoring the full canonical payload from
`.github/branch-protection/main.json`. Do not create or use a rollback that
relaxes enforcement.

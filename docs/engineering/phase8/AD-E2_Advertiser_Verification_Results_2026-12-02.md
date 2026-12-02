# AD E2 results: advertiser verification, suspension and restoration

**Status: Development complete for the backend and Gateway of this slice. Not deployed, not accepted.** 2 December 2026, from `main` at `87b399a`. Authority: the owner's accelerated development authorization of 2 December 2026 (DEC-P2-25, Phase 7 Advertising). DR-AD-12 (verification policy) and DR-AD-14 (suspension) are **not decided**, so every value they govern is read from `KOLOVIBE_ADVERTISING_POLICY_FILE` and fails closed. Live advertising, campaigns, billing and purchase channels are not part of this slice.

## What was built

The Events P7-E1b design, applied to Advertising (one design, no new rules):

| Area | Change |
| --- | --- |
| Data (`0003_advertiser_verification`, additive) | `VerificationCase` (one open case per advertiser), `VerificationEvidence` (structured text; no files until DR-AD-06), `VerificationDecision` (append-only), `AdvertiserEnforcement` (append-only) |
| Advertiser team (3) | Verification status (owner or manager), submit and respond (owner) |
| Reviewers (4) | Queue, case, claim, decision. Moderator or administrator, MFA, verified email and an `advertiser_review` grant covering the advertiser. Current or past members and the submitter see a 404 |
| Enforcement (2) | Suspend and restore. Step-up bound to the action, so they fail closed until Identity issues proofs. The restorer is never the person who suspended. Suspension cancels nothing |
| Gateway | 9 routes behind the closed `advertiser_accounts` and `advertising_admin` capabilities, using the shared `staff` caller class |
| Audit | 8 new `advertising.*` kinds in the service, in Audit and in the catalogue mirror |
| DOC-205 | The 9 operations move from `planned` to `local` |
| DRY | `verification.py` is now one of the shared modules that `scripts/test_domain_service_drift.py` keeps identical between Events and Advertising. The drift test also normalises audit-kind prefixes and capitalised entity names |

## Contract gaps recorded (in addition to Events G-1 to G-4, which apply here too)

| Gap | Effect here | Proposed correction |
| --- | --- | --- |
| AD-G-1: the proposed advertiser state machine has `verified → restricted` by an administrator, but DOC-205 has no advertiser restrict operation | No restrict operation. `restricted` stays reachable only in data, and restore accepts it | Add `POST /admin/advertisers/{id}/restrict`, mirroring Events, or drop the state |
| AD-G-2: the proposed state machine has a `rejected` advertiser state with an appeal, while DOC-205 keeps rejection on the case | A rejected case leaves the advertiser in `pending_verification`; resubmission is versioned and limited by policy | Decide whether appeal is a new case (as built) or a separate operation |

## Held back

- Business link (DR-AD-11): it needs an approved, signed, read-only Business call.
- Re-verification period (DR-AD-12).
- Campaigns, creatives, test-mode Google Mobile Ads and billing facts: later slices.

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/advertising` (the verification and enforcement tests ported from Events; the authorization matrix covers all 23 operations) | 99 run, PASS, 1 skipped (inherited) |
| `services/events` | 99 run, PASS, 1 skipped |
| `services/gateway` (1 new Advertising staff-route test) | 315 run, PASS, 18 skipped (pre-existing) |
| `services/audit` | 57 run, PASS, 1 skipped |
| `python -m unittest discover -s scripts` (domain drift now covers `verification.py`; the role matrix probes the new admin routes) | 675 run, PASS after the drift normalisation fix, 4 skipped |
| `makemigrations --check` for advertising, events, audit | No changes |
| `openapi-spec-validator` on DOC-205; Bandit on the new modules | Valid; no findings |

Not run: PostgreSQL integration and staging. Nothing is deployed.

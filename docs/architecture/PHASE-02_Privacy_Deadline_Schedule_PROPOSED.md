# Account deletion deadline schedule — recommendation (DEC-P2-17 section 4)

**Status: Owner chose option A plus C on 30 November 2026 at 09:05 UTC (DEC-P2-18).** Recorded in the provisional policy; legal review still required before production enforcement. Originally: PROPOSED for owner decision, 30 November 2026. The owner approved the deletion model in DEC-P2-17 section 4: immediate account disabling, session revocation, removal of public visibility, recoverable deletion states, legal holds, anonymization and restore-safe deletion. The owner also asked for an exact deadline schedule that resolves the conflict between two provisional values in the [provisional policy](PHASE-02_Provisional_Policy.yaml): `account_deletion_recovery_days: 30` and `account_deletion_processing_within_days: 30`. This document gives that schedule. Nothing here is executed, no deadline is changed silently, and no legal conclusion is made. Applicable legal review (#136, #165) must confirm the schedule before production enforcement.

## The conflict

Suppose both clocks start when the request is made (T0). A person can then cancel the deletion until T0+30 days, so no irreversible erasure can start before T0+30 days. Erasure must fan out to every service that holds the person's data (Creators, Content, Engagement, Moderation and Business today, Finance, Events and Advertising when built, with Identity and its notifications handled by Identity itself), and each must confirm. Points keeps its append-only non-cash ledger under the [erasure plan](../privacy/account-erasure-plan-PROPOSED.md); whether a closed account's ledger is pseudonymised is still an open retention decision. *Corrected 30 November 2026: this sentence first listed Points as an erasure participant, which the erasure plan does not provide.* So the irreversible work cannot also be *completed* by T0+30 days. One of the two values has to change meaning. A zero-latency erasure would be invented, and the owner ruled out silently shortening the recovery right or extending the deadline.

## Recommended schedule (option A)

| Step | Deadline from T0 (verified request) | What happens | Reversible? |
| --- | --- | --- | --- |
| 1 | Immediately (synchronous with the request) | Account disabled; all sessions and refresh tokens revoked; push device tokens deleted; public profile, videos, comments, reviews and listings hidden; notifications stopped except the deletion notices; confirmation shows the exact dates of steps 3 and 4 | Yes |
| 2 | T0 → T0+30 days | Recoverable `pending_deletion` state. The person can cancel by signing in with re-verification. Legal holds are evaluated, and any held category is recorded with basis, scope, owner and review date | Yes, until T0+30 days |
| 3 | T0+30 days | Recovery window closes. Irreversible erasure and anonymization fan out to every owning service through the existing erasure events | No |
| 4 | By T0+33 days (72 hours after step 3) | Every service confirms. Completion is verified against the erasure ledger, and the completion notice (GD-12) is sent. A service that has not confirmed raises an alert, and the request stays open. It is never reported complete early | No |
| 5 | By T0+63 days (step 4 + 30-day backup retention) | Backups that still contain the data age out. If a backup is restored before then, the erasure ledger is re-applied before the restored system serves traffic (restore-safe deletion) | No |

Under option A, "processing within 30 days" means that every reversible step (1 and 2) is done at once and the irreversible work starts no later than day 30. Verified completion on live systems follows by day 33, and backups age out by day 63. A person who chooses **"delete now"** (see option C) skips step 2: erasure starts at once and completes within 72 hours.

## Options

| Option | Recovery window | Live-system completion | Consequence |
| --- | --- | --- | --- |
| **A (recommended)** | 30 days (unchanged) | T0+33 days; backups T0+63 days | Keeps the approved recovery right. The completion date is stated, not silent. Legal review must confirm that day 33 and the backup age-out meet applicable obligations |
| B | 27 days (shortened) | T0+30 days | Meets a strict 30-day completion, but shortens the approved recovery right. The owner ruled this out without a new decision |
| C (add to A) | Waived only by the person's explicit choice | T0+72 hours | Lets people who want immediate deletion have it. Needs clear wording and a step-up confirmation |

**Recommendation: A plus C,** subject to legal review before production enforcement. The 72-hour confirmation budget is a proposed engineering target. It must be measured on staging with the erasure fan-out before it is relied on.

## Configuration that would change on approval

`account_deletion_recovery_days: 30` (unchanged); add `account_deletion_erasure_confirmation_hours: 72`, `account_deletion_live_completion_days: 33`, `account_deletion_backup_ageout_days: 63` and `account_deletion_immediate_option: true`; redefine `account_deletion_processing_within_days: 30` as "irreversible processing starts by". These stay `production_enforcement: false` until legal review.

# P7-E2b results: publication review, publish and unpublish

**Status: Partial.** The backend and Gateway for submission, withdrawal, reviewer queue, claim and decision, publish and unpublish are development complete. Cancellation, event suspension and restoration, the cancellations report, edits to published events and claim expiry are **Missing** (see "Not built"). Nothing is deployed or accepted. 2 December 2026, on top of E2a (#364). Authority: the owner's accelerated development authorization of 2 December 2026 (DEC-P2-25), within the E02 direction accepted under DEC-P2-24. DR-EV-14 is **not decided**, so every value it governs is read from the reviewed policy file and fails closed.

## What was built

| Area | Change |
| --- | --- |
| Data (`0005_event_review_decisions`, additive) | `EventReviewDecision`: append-only record of the revision, reviewer, outcome, reason code and policy version |
| Organizer team (4) | Submit, withdraw, publish, unpublish (owner or manager, the event's current `version`). DOC-205 `p2_post_organizers_id_events_event_submit`, `_withdraw`, `_publish`, `_unpublish` |
| Reviewers (4) | Queue, revision detail, claim, decision. Moderator or administrator with MFA, a verified email and an `event_review` grant covering the organizer. DOC-205 `p2_get_admin_events_review`, `_review_id`, `p2_post_admin_events_review_id_claim`, `_decision` |
| Drafts (E2a change) | After a reviewer requests changes or rejects, the team's next edit starts a new draft revision. The decided revision is kept unchanged |
| Gateway | 4 team routes behind `event_organizer` and 4 staff routes behind `event_admin`. Both flags stay closed |
| Audit | 8 new `events.*` kinds in the service, in Audit's `PRODUCER_KINDS` and in the catalogue mirror |
| DOC-205 | 8 operations move from `planned` to `local` |

## Rules enforced

1. **Review before publication (EV-R-016, DR-EV-14 recommendation).** The flow is: draft, then submitted (`in_review`), then claimed, then decided.
   - `approve` makes the event `approved`.
   - `changes_requested` makes it `changes_requested`.
   - `reject` returns it to `draft` with the rejected revision kept.
   - A decided revision is never edited.
2. **Policy fails closed (DR-EV-14).** `event_review_reason_codes` and `event_review_policy_version` come only from `KOLOVIBE_EVENTS_POLICY_FILE`. A decision must cite the current policy version, or it gets `409 policy_version_mismatch`. Only the outcomes `approve`, `changes_requested` and `reject` apply to an event.
3. **Revalidation.** Submit and publish re-check the stored candidate against today's clock and policy. These are the same checks E2a applies: a future start, a valid length and time zone, and a venue the organizer still owns.
4. **Reviewer independence.**
   - These reviewers get a 404 that looks like an unknown revision: one without a covering grant, a current or past member of the organizer, and the person who submitted the revision.
   - Draft and withdrawn revisions are invisible to reviewers.
   - A decision needs the reviewer's own claim and the revision's current version. A second claim is refused.
5. **Reviewer privacy.** The team's revision views always return `claimed_by: null`, so organizers never learn which reviewer holds their case.
6. **Publish preconditions.** The event and its latest revision must be approved, the organizer must be `verified` (not pending, restricted, suspended or closed), and the schedule must still be valid. Otherwise the answer is `409 state_conflict`, `organizer_not_verified` or `event_time_invalid`.
7. **Unpublish** returns the event to `approved` (see gap P-1). The team may always take its own event down, including while the organizer is suspended.
8. **Withdraw** is allowed only before a decision. The revision becomes an editable draft again and any claim is cleared.

## Contract gaps recorded (no invented endpoints)

| Gap | Effect here | Proposed correction |
| --- | --- | --- |
| P-1: the DOC-205 unpublish operation moves `published` to `approved`, but the event lifecycle lists an `unpublished` state | The operation transition is followed, and `unpublished` is unused | Pick one in DOC-205. If `unpublished` stays, allow publish from it |
| P-2: `P2EventRevision.claimed_by` is required, and the same schema serves both the team and reviewers | `claimed_by` is null for the team | Document that the team view redacts it, or split the schemas |
| P-3: the claim of an expired claim "under policy" needs a review time limit (DR-EV-14) | A claim is held until a decision or a withdrawal | Add a claim TTL once DR-EV-14 sets it |
| P-4: `GET /admin/events/cancellations` returns `P2Counters` with no defined scope or filters | Not built | Define the report with cancellation (E2c) |

## Not built (Missing)

- Organizer cancel and admin suspend, restore and cancel. Each needs step-up bound to the action, and these will fail closed like E1b enforcement. They are planned as the next slice, E2c. With no tickets yet, cancellation has no refunds to start.
- Edits to an approved or published event: a new revision while the approved one stays public, with a material-field list (DR-EV-14).
- Public discovery projections (E3). Nothing is public yet, so unpublish has nothing to invalidate.

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/events` (13 new tests: the full flow, reviewer privacy, changes requested with a new revision, rejection, withdrawal, versions and states, revalidation, suspended organizers, grant scope and affiliation, submitter exclusion, draft invisibility, the decision preconditions, fail-closed policy, second claims; the authorization matrix covers all 42 operations) | 120 run, PASS, 1 skipped (inherited) |
| `services/gateway` (1 new test: staff gating with a verified email, claim forwarding, the four team commands) | 317 run, PASS, 18 skipped (pre-existing) |
| audit 57, advertising 99 | PASS (pre-existing skips only) |
| `python -m unittest discover -s scripts` (the gateway role matrix probes the 4 new staff routes) | 675 run, PASS, 4 skipped (pre-existing) |
| `makemigrations --check` (events, audit, advertising), `check_structure.py`, `openapi-spec-validator` on DOC-205, Bandit on `publication.py`, `drafts.py` and `policy.py` | Clean |

Not run: PostgreSQL integration, Flutter screens and console pages (Phase 8 thread), and staging. Nothing is deployed.

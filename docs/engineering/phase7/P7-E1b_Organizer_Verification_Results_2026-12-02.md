# P7-E1b results: organizer verification, restriction, suspension and restoration

**Status: Development complete for the backend and Gateway of this slice. Not deployed, not accepted.** 2 December 2026, from `main` at `e949396`. Authority: the owner's accelerated development authorization of 2 December 2026 (DEC-P2-25), within the E02 direction accepted under DEC-P2-24 and the DEC-P2-23 role split. DR-EV-11 and DR-EV-13 are **not decided**, so every value they govern is read from the reviewed policy file and fails closed.

## What was built

| Area | Change |
| --- | --- |
| Data (`0003_organizer_verification`, additive) | `VerificationCase` (one open case per organizer, enforced by the database), `VerificationEvidence` (structured text: kind and reference; no files), `VerificationDecision` (append-only: reviewer, outcome, reason code, policy version), `OrganizerEnforcement` (append-only: action, actor, reason code, from and to state) |
| Organizer team (3) | Verification status (owner or manager), submit and respond (owner). DOC-205 `p2_get/post_organizers_id_verification`, `..._respond` |
| Reviewers (4) | Queue, case detail, claim, decision. Moderator or administrator with MFA, a verified email and an `organizer_review` grant covering the organizer |
| Enforcement (3) | Restrict, suspend, restore. Moderator or administrator with MFA, a verified email and step-up bound to the action |
| Gateway | 10 routes behind the existing closed `event_organizer` and `event_admin` capabilities. There is a new `staff` caller class (an MFA moderator or administrator session). `principal()` can now also require a verified email |
| Audit | 9 new `events.*` kinds, in the service, in Audit's `PRODUCER_KINDS` and in the catalogue mirror. The contract tests keep the three equal. No Audit migration is needed |
| DOC-205 | The 10 operations move from `planned` to `local` |

## Rules enforced

1. **Verification is a reviewer case with a reason code (EV-R-003).** The states follow DOC-205: submitted, claimed, information requested, approved or rejected.
   - Approval moves a `pending_verification` organizer to `verified`.
   - An organizer that is restricted or suspended keeps that state, and restoring it later returns it to `verified`.
2. **Policy fails closed (DR-EV-11, DR-EV-13).** These values come only from `KOLOVIBE_EVENTS_POLICY_FILE`:
   - `verification_evidence_kinds`
   - `verification_reason_codes`
   - `verification_policy_version`
   - `max_verification_submissions`
   - `enforcement_reason_codes`

   A missing or malformed value answers `503 policy_unavailable`. A decision must cite the current policy version, or it gets `409 policy_version_mismatch`.
3. **Reviewer independence.**
   - A reviewer without a covering grant, a current or past member of the organizer, and the person who submitted the case all get a 404 for that case. To them it looks the same as a case that does not exist.
   - A decision needs the reviewer's own claim and the case's current version.
4. **Separation of duties on enforcement.**
   - The person who restores is never the person who last restricted or suspended.
   - Staff who are or were members of the organizer cannot act on it.
5. **Step-up.** Restrict, suspend and restore use the DOC-205 operationIds as purposes, with the same action digest as E1a. Until Identity issues Events proofs they refuse with `403 step_up_required`. Verification itself needs no step-up, so it works end to end today, once an administrator can issue the reviewer grant. Issuing that grant needs step-up too, which is the E1a dependency.
6. **Suspension cancels nothing.** There are no events, sales or refunds yet. When they exist, a suspension pauses them and never cancels paid tickets by itself (DR-EV-13 recommendation, slice E7).

## Contract gaps recorded (no invented endpoints)

| Gap | Effect here | Proposed correction |
| --- | --- | --- |
| G-1: `P2OrganizerView.membership_role` is required (owner, manager or checkin), but restrict, suspend and restore return it to staff, who hold no membership | Staff answers carry `membership_role: null` | Allow null, or give staff a separate admin organizer view |
| G-2: `P2VerificationCaseList` items are full `P2VerificationCase` objects with the evidence array, which puts every applicant's evidence in a bulk read | The queue returns `evidence: []`, and evidence is read per case (an audited read) | Give queue items a summary schema without evidence |
| G-3: `P2VerificationView` has a `withdrawn` state but there is no withdraw operation | Not built | Add an owner withdraw operation, or drop the state |
| G-4: re-verification period (DR-EV-11) | Not built: it needs a scheduler and an owner value | Build it with the period once DR-EV-11 is decided |

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/events` (17 new tests for verification, reviewer independence, enforcement and fail-closed policy; the authorization matrix covers all 25 operations) | 99 run, PASS, 1 skipped (inherited) |
| `services/gateway` (1 new test for staff routes) | 295 run, PASS, 18 skipped (pre-existing) |
| advertising 82, audit 57, business 244, identity 272 | PASS (pre-existing skips only) |
| `python -m unittest discover -s scripts` (the role matrix probes the 7 new admin routes) | 658 run, PASS, 4 skipped (pre-existing) |
| `makemigrations --check` for events, advertising, audit, gateway, business, identity | No changes |
| `openapi-spec-validator` on DOC-205 | Valid |
| Bandit on `verification.py` and `enforcement.py` | No findings |

Not run: PostgreSQL integration, Flutter screens and console pages (owned by the Phase 8 thread), and staging. Nothing is deployed.

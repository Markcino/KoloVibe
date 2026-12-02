# P7-E2c results: event cancellation, suspension and restoration

**Status: Partial.** The backend and Gateway for organizer cancellation, and for staff suspension, restoration and cancellation, are development complete. All four are step-up operations, and they **fail closed** until Identity issues Events step-up proofs, so none of them can run end to end today. The cancellations report (`GET /admin/events/cancellations`) is **Missing** (gap P-4 in the E2b results). Nothing is deployed or accepted. 2 December 2026, from `main` at `2e5f6fa`. Authority: the owner's accelerated development authorization of 2 December 2026 (DEC-P2-25). DR-EV-13 and DR-EV-26 are **not decided**, so their reason codes are read from the reviewed policy file and fail closed.

## What was built

| Area | Change |
| --- | --- |
| Data (`0006_event_enforcement`, additive) | `EventEnforcement`: an append-only record of the action (cancel, suspend or restore), the side (team or staff), the actor, the reason code, and the from and to states |
| Organizer team (1) | Cancel, owner only. DOC-205 `p2_post_organizers_id_events_event_cancel` |
| Staff (3) | Suspend, restore, cancel. Moderator or administrator with MFA and a verified email. DOC-205 `p2_post_admin_events_id_suspend`, `_restore`, `_cancel` |
| Gateway | 1 team route behind `event_organizer` and 3 staff routes behind `event_admin`. Both flags stay closed. A client-sent `X-Step-Up-Token` is never forwarded |
| Audit | 4 new `events.*` kinds, mirrored in Audit and the catalogue |
| DOC-205 | 4 operations move from `planned` to `local` |

## Rules enforced

1. **Step-up is bound to the action (Decision G).** The purpose is the DOC-205 operationId and the resource is the event. The digest covers the whole command, so a proof for one reason code or version does not authorize another. Without a matching attestation the answer is `403 step_up_required`.
2. **Policy fails closed.**
   - Organizer cancellation needs a code from `event_cancellation_reason_codes` (DR-EV-26).
   - Staff actions need a code from `enforcement_reason_codes` (DR-EV-13).
   - A missing list answers `503 policy_unavailable`.
3. **Organizer cancel.**
   - Owner only (a manager gets 404) and needs the current `version`.
   - An event in review must be withdrawn first.
   - A suspended event can only be cancelled by staff, so a team cannot cancel its way out of a suspension.
4. **Staff suspend** applies to approved or published events. Staff who are or were members of the organizer get `409 reviewer_conflict`.
5. **Staff restore.**
   - The restorer must be a different person from the last suspender (`409 separation_of_duties`).
   - The event returns to `published` only if it was published, the organizer is still verified and the start is still in the future. Otherwise it returns to `approved`, and the team decides whether to publish again.
6. **Staff cancel** applies to any event that is not already cancelled or completed.
7. **Cancellation leaves review.** A submitted or claimed revision of a cancelled event becomes `superseded` and its claim is cleared, so it leaves the reviewer queue.
8. **No money moves.** No tickets, sales or refunds exist yet, so cancellation starts no refund. When tickets arrive (E4, E7), a cancellation will revoke them and queue refunds through Finance (DR-EV-26 recommendation). A client call never settles money.

## Contract gaps recorded

| Gap | Effect here | Proposed correction |
| --- | --- | --- |
| C-4: the admin event suspend, restore and cancel operations declare no review grant, although their object rule mentions a "scoped active grant" | They follow the E1b organizer enforcement design: staff role, MFA, verified email, step-up and no membership. No grant is required | Name the grant in DOC-205 if one is intended (for example `event_review`) |
| C-5: the DOC-205 cancel transition lists states from other resources (`pending_payment`, `requested`, `active`, `scheduled`) | Event lifecycle states are used | Give the event cancel operation its own `from` list |

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/events` (8 new tests: fail-closed step-up, a proof for another command, owner-only cancel with reasons, versions and states, suspend and restore with separation of duties, restore to approved when publication no longer holds, staff cancel removing an open revision from review, former members and unknown events; the authorization matrix covers all 46 operations and checks each step-up purpose is named in its handler) | 128 run, PASS, 1 skipped (inherited) |
| `services/gateway` (1 new test: the 4 routes forward with `step_up: null` even when a client sends a token; staff routes need a verified email) | 318 run, PASS, 18 skipped (pre-existing) |
| audit 57, advertising 99 | PASS (pre-existing skips only) |
| `python -m unittest discover -s scripts` | 675 run, PASS, 4 skipped (pre-existing) |
| `makemigrations --check`, `check_structure.py`, `openapi-spec-validator` on DOC-205, Bandit on `event_enforcement.py` | Clean |

Not run: PostgreSQL integration, Flutter screens and console pages, and staging. Nothing is deployed.

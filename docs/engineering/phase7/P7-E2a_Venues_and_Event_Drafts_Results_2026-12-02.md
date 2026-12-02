# P7-E2a results: venues, event drafts and revisions

**Status: Partial.** The backend and Gateway for venues, event drafts and revisions are development complete. Categories and event images are blocked by contract gaps (below). Nothing is deployed or accepted. 2 December 2026, from `main` at `bb410b1`. Authority: the owner's accelerated development authorization of 2 December 2026 (DEC-P2-25), within the E02 direction accepted under DEC-P2-24. DR-EV-14, DR-EV-15 and DR-EV-16 are **not decided**, so every value they govern is read from the reviewed policy file and fails closed.

## What was built

| Area | Change |
| --- | --- |
| Data (`0004_venues_and_event_drafts`, additive) | `Venue` (per organizer, versioned), `Event` (state from `draft` to `completed`, versioned), `EventRevision` (numbered per event and unique in the database; the reviewable candidate is JSON; submitter and claimer ids) |
| Venues (3) | List, create, update. Owner or manager. DOC-205 `p2_get/post_organizers_id_venues`, `p2_patch_organizers_id_venues_venue` |
| Events (4) | List, create, get, update. Owner or manager. Create writes revision 1 as a draft. DOC-205 `p2_get/post_organizers_id_events`, `p2_get/patch_organizers_id_events_event` |
| Revisions (2) | List and get. Owner or manager. DOC-205 `p2_get_organizers_id_events_event_revisions`, `..._revisions_revision` |
| Gateway | 9 routes behind the existing closed `event_organizer` capability. Signed-in non-privileged caller; the service re-checks membership |
| Audit | 4 new `events.*` kinds (`venue_created`, `venue_updated`, `event_created`, `event_updated`) in the service, in Audit's `PRODUCER_KINDS` and in the catalogue mirror. No Audit migration is needed |
| DOC-205 | The 9 operations move from `planned` to `local` |

## Rules enforced

1. **Team only.** Owners and managers manage venues and drafts. Check-in staff, other organizers' members and strangers get a 404, which looks the same as a missing organizer, venue or event. A venue from another organizer cannot be attached to an event (404).
2. **Closed and suspended organizers cannot write** (`409 organizer_closed` / `organizer_suspended`).
3. **Policy fails closed (DR-EV-15).** These come only from `KOLOVIBE_EVENTS_POLICY_FILE`: `counties`, `event_timezones` (each must be a real IANA zone) and `max_event_length_hours`. A missing or malformed value answers `503 policy_unavailable`. No county, city or time-zone list is invented in code.
4. **Structural time rules (no policy needed).** Times must carry an offset. An event must start in the future and end after it starts, within the policy maximum. Otherwise the answer is `409 event_time_invalid`.
5. **Versioned edits.** An event update requires the event's current `version`. A venue update checks `version` when it is sent (see gap V-1). A stale version gets `409 stale_version`.
6. **Revisions.** Content lives in revisions. A draft revision is edited in place. Only a `draft` or `changes_requested` event whose latest revision is still a draft can be edited (`409 state_conflict`). Submission, review, publication, edits to published events (a new revision), unpublishing and cancellation arrive with E2b (DR-EV-14).
7. **Refused, not ignored.** `category_id` and `image_asset_id` answer `400 field_not_supported` rather than being silently dropped. Unknown fields such as `state` are refused by the shared parser.
8. **Abuse bounds.** At most 200 venues and 200 open drafts per organizer. These are engineering limits in `limits.py`, not product policy.

## Contract gaps recorded (no invented endpoints)

| Gap | Effect here | Proposed correction |
| --- | --- | --- |
| C-1: `P2EventWrite.category_id` is a UUID, but `P2CategoryView` identifies a category only by `key`, and DR-EV-15 has not supplied the category list | Categories are not accepted (`field_not_supported`) | Change `P2EventWrite` to `category_key`, and supply the list under DR-EV-15 |
| C-2: `image_asset_id` needs Content to confirm that the asset belongs to the caller and is approved | Images are not accepted | Add a Content ownership check (signed internal read) in a later slice |
| C-3: the public `GET /event-categories` needs anonymous Gateway access | Held for E3 discovery | Build it with E3 |
| V-1: DOC-205 declares a version precondition for venue updates, but `P2Venue` has no `version` field | `version` is accepted and checked when sent, and is optional | Add `version` to `P2Venue` |
| V-2: `P2VenueView` requires `county`, but `P2Venue` makes it optional | `county` is required on write | Make `county` required in `P2Venue` |
| V-3: `P2Venue` has `city`, but `P2VenueView` does not | `city` is stored and shown in an event's embedded venue, but not in the venue view | Add `city` to `P2VenueView` |

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/events` (8 new tests: venues, fail-closed policy, cross-organizer isolation, drafts, versioning, time rules, refused fields, check-in staff and suspended organizers; the authorization matrix covers all 34 operations) | 107 run, PASS, 1 skipped (inherited) |
| `services/gateway` (1 new test: nested path ids are forwarded, body and query collisions are refused) | 316 run, PASS, 18 skipped (pre-existing) |
| audit 57, advertising 99, business 244 | PASS (pre-existing skips only) |
| `python -m unittest discover -s scripts` (one closure-contract assertion updated: the revision history is now `local`) | 675 run, PASS, 4 skipped (pre-existing) |
| `makemigrations --check` for events, audit, advertising, business, gateway; `check_structure.py` | No changes; structure OK |
| `openapi-spec-validator` on DOC-205 | Valid |
| Bandit on `drafts.py` and `policy.py` | No findings |

Not run: PostgreSQL integration, Flutter event editor screens (owned by the Phase 8 thread), and staging. Nothing is deployed.

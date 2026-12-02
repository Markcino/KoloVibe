# P7-E3a results: public event discovery

**Status: Partial.** The backend and Gateway for the public event list, event detail and category list are development complete, behind a new closed `event_discovery` capability. Category filtering, the Flutter discovery screens and cancelled-event detail for ticket holders are **Missing** (see below). Nothing is deployed or accepted. 2 December 2026, from `main` after #366. Authority: the owner's accelerated development authorization of 2 December 2026 (DEC-P2-25). DR-EV-15 is **not decided**, so the category list and the discovery window come only from the reviewed policy file and fail closed.

## What was built

| Area | Change |
| --- | --- |
| Data (`0007_event_listings`, additive) | `EventListing` is the public projection of a published event. It holds the approved revision's allowlisted fields and a venue snapshot taken at publication |
| Projection upkeep | Publish writes the listing. Unpublish, suspension and cancellation (team or staff) remove it. A restore to `published` writes it again |
| Public reads (3) | `public_event_list`, `public_event_get`, `event_category_list`, for anonymous callers and every signed-in role. DOC-205 `p2_get_events`, `p2_get_events_event`, `p2_get_event_categories` |
| Shared dispatcher (Events and Advertising, kept identical) | The Business anonymous-read rule is reused: role `anonymous` comes only with the nil actor and never with MFA, a verified email or a step-up attestation. Throttling is per account, or per client address for anonymous callers. No existing operation admits `anonymous` |
| Gateway | New capability `event_discovery`, closed by default and opened locally by `LOCAL_EVENTS_ENABLED`. New `public` caller class reusing the Business `_optional_session` rule: no credential means anonymous, and a credential that is sent must be valid (401 otherwise, never downgraded). The anonymous-route allowlist in `scripts/test_gateway_route_contract.py` now lists the three routes |
| DOC-205 | 3 operations move from `planned` to `local` |

## Rules enforced

1. **Only published, reviewed content is public.**
   - Reads come only from `EventListing`, never from drafts or revisions.
   - Drafts, unpublished, suspended and cancelled events are 404.
   - A later venue edit does not reach the public until the event is published again, because the venue is snapshotted.
2. **Organizer standing.** A listing is shown only while its organizer is `verified`. Restricting, suspending or closing an organizer hides all its events at once.
3. **Allowlisted fields.** The public view carries id, state, version, title, description, times, time zone and venue. It never includes an account, organizer, reviewer, revision or inventory identifier.
4. **Search.**
   - Results are published events that have not ended and that overlap the requested window, soonest first.
   - Filters: `q` (title or description), `county`, `from` and `to`.
   - The window may not exceed `max_discovery_window_days`, or the answer is `400 date_range_invalid`.
   - Unknown parameters are refused, and so is `category` (`400 field_not_supported`; gap C-1).
5. **Signed cursors.** Cursors are HMAC-signed keyset positions bound to the exact filters. A forged cursor, or one reused with other filters, gets 400. There is no offset paging.
6. **Policy fails closed.** `event_categories` is an ordered list of `{key, label}` with unique code keys. Together with `max_discovery_window_days` it answers `503 policy_unavailable` when absent or malformed.
7. **Abuse control.** The `public_read` budget is 1,200 an hour per account or client address. This is the same engineering default as Business DR-BZ-22, not product policy.

## Not built (Missing) and gaps

| Item | Status |
| --- | --- |
| Category filter and category on events (C-1) | Missing until DOC-205 identifies a category by key and DR-EV-15 supplies the list |
| `P2PublicEvent.state = cancelled` detail for the event's own ticket holders or administrators | Missing until tickets exist (E4). Cancelled events are 404 to the public |
| `image_asset_id` (C-2) | Missing until Content confirms ownership |
| Flutter discovery, search and detail screens | Phase 8 thread |
| Client address for throttling | Anonymous budgets are per address only where the edge sets `KOLOVIBE_TRUSTED_CLIENT_IP_HEADER`. Without it, anonymous callers share one bucket, the same as Business |

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/events` (12 new tests: public shape, drafts and unpublished events, organizer standing, venue snapshot, ordering and signed cursors, filters and window, ended events, categories and malformed policy, anonymous callers limited to public reads, per-address throttling, unknown events, the projection under suspend, restore and cancel; anonymous envelope tampering added to the matrix, which covers all 49 operations) | 140 run, PASS, 1 skipped (inherited) |
| `services/gateway` (1 new test: anonymous without a credential, 401 for a bad credential, unknown parameters refused) | 319 run, PASS, 18 skipped (pre-existing) |
| advertising 99 (shared dispatcher), audit 57 | PASS (pre-existing skips only) |
| `python -m unittest discover -s scripts` (domain drift and the anonymous-route allowlist) | 675 run, PASS, 4 skipped (pre-existing) |
| `makemigrations --check`, `check_structure.py`, `openapi-spec-validator` on DOC-205, Bandit | Clean |

Not run: PostgreSQL integration, Flutter, staging and performance. Nothing is deployed.

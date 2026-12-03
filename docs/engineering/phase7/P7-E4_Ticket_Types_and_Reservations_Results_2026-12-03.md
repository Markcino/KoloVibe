# P7-E4 results: sandbox ticket types and reservations

**Status: Partial.** Ticket types, inventory, public availability, reservations, holds, expiry and a sweep command are development complete in the backend and Gateway. They sit behind the closed `event_organizer`, `event_discovery` and new `event_checkout` capabilities. No money moves: there are no orders, payments, fees, tickets or ledger entries (E5, E6). Nothing is deployed or accepted. 3 December 2026, stacked on E3a (#367). Authority: the owner's choice of "Sandbox ticketing (E4)" on 3 December 2026, under DEC-P2-25. DR-EV-20 and DR-EV-23 are **not decided**, so their values come only from the reviewed policy file and fail closed.

## What was built

| Area | Change |
| --- | --- |
| Data (`0008_ticket_types_and_reservations`, additive) | `TicketType`: one currency, integer minor units, total, reserved and sold counts. A database check refuses reserved + sold above the total. `Reservation`: active, converted, released or expired; the snapshot hash; the expiry time. `ReservationItem`: the quantity and the unit price at the time of the hold |
| Organizer team (4) | List, create, update, pause ticket types (owner or manager). DOC-205 `p2_get/post_organizers_id_events_event_ticket_types`, `p2_patch_..._ticket_type`, `..._pause` |
| Public (1) | Ticket types of a publicly listed event, with an availability band and never an exact count. DOC-205 `p2_get_events_event_ticket_types` |
| Buyers (3) | Create (verified email), get, release a reservation, own only. DOC-205 `p2_post_events_event_reservations`, `p2_get_reservations_id`, `p2_delete_reservations_id` |
| Expiry | Lazy expiry on reads and new holds, plus `manage.py expire_reservations` for a scheduled sweep. No scheduler is configured (an operations task) |
| Gateway | 8 routes. New capability `event_checkout`, closed by default. The public route is added to the anonymous-route allowlist |
| Audit | 5 new `events.*` kinds, mirrored in Audit and the catalogue |
| DOC-205 | 8 operations move from `planned` to `local` |

## Rules enforced

1. **Exact money (DR-EV-20).** `ticket_currencies` in policy lists each ISO code with its minor-unit exponent.
   - Amounts follow the DOC-205 `P2Money` string form.
   - More decimals than the currency allows is refused (400), never rounded.
   - Floats and exponents are refused.
   - A currency withdrawn from policy makes every view and sale in it fail closed.
2. **One currency per reservation.** There is no conversion (`409 currency_mismatch`).
3. **Never oversold.** A hold is one transaction under row locks on the ticket types, taken in id order. The database check is a second barrier. Sold-out requests get `409 sold_out`.
4. **Limits from policy (DR-EV-23).** These values fail closed:
   - `reservation_hold_minutes`
   - `max_tickets_per_order` (`409 order_limit`)
   - `max_tickets_per_account_per_event` (`409 account_limit`), which counts the account's active holds
5. **Buyers' prices are stable.** Once any inventory of a type is held or sold, its price and currency cannot change (`409 price_locked`). The total cannot drop below what is held or sold (`409 quantity_below_committed`).
6. **Sales windows.** Sales must open before they close and close by the event's end (`409 sales_window_invalid`). Without an end, sales close when the event ends.
7. **Only listed events sell.** A hold needs a published event of a verified organizer. This is re-checked inside the locked transaction.
8. **Expiry never revives.** An expired or released hold returns its inventory once. A late release is recorded as `expired` and answers `409 reservation_expired`.
9. **Privacy.** Reservations are visible only to the account that holds them. Anyone else gets 404. Public views show bands only, never counts.
10. **Abuse control.** The `reserve` budget is 30 an hour per account. This is an engineering default; DR-EV-23 asks for an owner value.

## Gaps and limits

| Item | Status |
| --- | --- |
| T-1: ticket types are not part of the reviewed revision, although DR-EV-14 lists price as material | A price cannot change once anything is held or sold, but a new or edited ticket type is not re-reviewed. This needs a DR-EV-14 decision |
| T-2: `availability_band = limited` needs an owner threshold | Never shown |
| T-3: no resume operation for a paused ticket type in DOC-205 | Pausing is one-way for now. Add a resume operation |
| T-4: `P2TicketType.version` is optional in DOC-205, but an update needs a version precondition | Required on update |
| Orders, fees (DR-EV-21), sandbox payment adapter, late-payment rule (DR-EV-24), tickets | Missing (E5, E6) |
| Per-account limit including bought tickets | Holds only until tickets exist |
| Scheduled sweep | The command exists, but no schedule is configured |

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/events` (14 new tests: exact money, windows, fail-closed policy and currency list, cancelled events, pause, price and floor locks, public bands, holds and totals, release, oversell, order and account limits, verified email, duplicate and foreign types, currency mismatch, lazy and swept expiry, late release, unpublished events; the matrix covers all 57 operations) | 154 run, PASS, 1 skipped (inherited) |
| `services/gateway` (1 new test: verified email for holds, path ids only, DELETE forwarding) | 320 run, PASS, 18 skipped (pre-existing) |
| audit 57, advertising 99 | PASS (pre-existing skips only) |
| `python -m unittest discover -s scripts` (route contract with the new public route) | 675 run, PASS, 4 skipped (pre-existing) |
| `makemigrations --check`, `check_structure.py`, `openapi-spec-validator` on DOC-205, Bandit, Ruff on the new files | Clean |

Not run: PostgreSQL concurrency tests (row locks matter there, and SQLite serialises writes), Flutter, staging and load. Nothing is deployed.

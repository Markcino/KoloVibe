# P7-E5a results: ticket orders

**Status: Partial.** Buyers can turn a reservation into an order, read and cancel their own orders, and organizer teams can list an event's orders. This is development complete in the Events backend and Gateway, behind the closed `event_checkout` capability. Payment, ticket issuance and refunds are **Missing** (E5b, E5c, E6). No money moves. Nothing is deployed or accepted. 3 December 2026, from `main` after #369.

**Authority:**
- The owner's choice of "Finance owns payment (DEC-P2-24)" on 3 December 2026.
- DEC-P2-24 and the DOC-205 order lifecycle: only a Finance-verified payment success can mark an order paid or issue tickets, and Events never posts or infers money.
- DEC-P2-25 (sandbox development).

**Not decided:** DR-EV-21 (fees and tax) and DR-EV-25 (buyer refunds). Their values come only from the policy file, and every order fails closed without them.

## What was built

| Area | Change |
| --- | --- |
| Data (`0009_orders`, additive) | `Order` stores the event, organizer, reservation (one order per reservation), buyer, the DOC-205 order states, version, currency, subtotal, fee, total, fee bearer, fee and refund policy ids, the frozen pricing snapshot and its SHA-256 digest, the payment id (always empty until E5b), and the expiry time. Database checks allow only these states and require a total above 0. The total must equal subtotal plus fee when the buyer bears the fee. When the organizer bears it, the total must equal the subtotal and the fee cannot exceed it |
| Buyers (4) | `order_create` (verified email), `order_get`, `order_list`, `order_cancel`, for the buyer's own orders only. DOC-205 `p2_post_events_event_orders`, `p2_get_orders`, `p2_get_orders_id`, `p2_post_orders_id_cancel` |
| Organizer team (1) | `organizer_order_list` (owner or manager) shows the state, total and time of each order, never the buyer. DOC-205 `p2_get_organizers_id_events_event_orders` |
| Policy | `ticket_fee_policy` gives `{id, percent_bps, fixed_minor per currency, bearer, rounding}`. `ticket_refund_policy_id` is a uuid. `order_cancellation_reason_codes` is a list. All have no default and fail closed |
| Gateway | 5 routes under `event_checkout` |
| Audit | `events.order_created` and `events.order_cancelled` are mirrored in Audit and the catalogue |
| DOC-205 | 5 operations move from `planned` to `local` |

## Rules enforced

1. **The price is frozen.** When the order is created, the snapshot records:
   - the reserved lines and unit prices, and the reservation's own snapshot digest;
   - the fee policy's id, rate, fixed part, bearer and rounding;
   - the subtotal, fee and total;
   - the refund policy id.

   The order carries the snapshot's digest. Nothing changes it afterwards.
2. **Fees come from policy only (DR-EV-21).**
   - The percentage applies to each line and is rounded per line in the policy's mode (`half_up`, `half_even` or `down`). The fixed part applies once per order in the order's currency.
   - A currency the policy has no fixed part for fails closed. An organizer-borne fee above the price is refused (`409 fee_exceeds_price`).
   - Tax is not modelled.
3. **Free orders wait.** A total of 0 is refused (`409 free_order_unsupported`) until free-ticket issuance is decided, because such an order would need no payment.
4. **Ownership.** Only the reservation's holder, with a verified email, can order it. Every other caller gets 404, and so does an event that is no longer publicly listed. A reservation can have only one order (`409 order_exists`), and the database refuses a second one.
5. **Inventory stays held and never oversells.** The reservation remains active while the order waits for payment.
   - The buyer cannot release the hold separately (`409 order_pending`).
   - Cancelling the order releases the hold once.
   - When the hold expires, lazily or through `expire_reservations`, the pending order expires with it. It never revives.
   - Cancelling after the hold lapsed records the order as expired and answers `409 order_expired`.
6. **Cancel.** Only `pending_payment` can be cancelled, at the order's current version (`409 stale_version`), with a reason code from policy. A paid order needs a refund (E6).

## Gaps and limits

| Item | Status |
| --- | --- |
| Finance payment intent, sandbox simulator and journal (E5b) | Missing. Next slice. It also removes the Events-to-Finance `ticket_sale_captured` contract merged in #369, per the owner's choice |
| Payment outcome to Events and ticket issuance under the inventory lock; late payment goes to `exception` (E5c) | Missing |
| `/internal/events/order-pricing/{id}` for Finance | Missing (E5b) |
| Fee formula shape (per-line percentage, fixed part per order) and tax | The values are policy. The shape follows the DR-EV-21 recommendation and needs owner and legal confirmation |
| Cancelling or suspending an event does not yet end its active holds and pending orders | Missing. They expire with their holds within `reservation_hold_minutes`. Ordering is refused once the event is no longer listed |
| Free tickets | Blocked by a decision on free-ticket issuance |

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/events` (16 new tests in `test_orders.py`, covering: the frozen snapshot and digest, three rounding modes and the organizer bearer, 10 fail-closed policy cases, an organizer fee above the price, free orders, ownership and verified email, one order per reservation, database checks, expired or released holds, unlisted events, own reads, cancel once with stale and state conflicts, cancel vocabulary fails closed, the hold kept while an order is pending, lazy and swept expiry, cancel after a lapsed hold, and the team view without the buyer; the matrix now covers all 62 operations) | 170 run, PASS, 1 skipped (inherited) |
| `services/gateway` (1 new test: verified email for orders, path ids only, unknown query refused) | 321 run, PASS, 18 skipped (pre-existing) |
| audit 57, advertising 99 | PASS (pre-existing skips only) |
| `python -m unittest discover -s scripts` | 675 run, PASS, 4 skipped (pre-existing) |
| `makemigrations --check`, `check_structure.py`, `openapi-spec-validator` on DOC-205, Bandit, Ruff on the new files | Clean |

Not run: PostgreSQL concurrency, Flutter, staging and load. Nothing is deployed.

# Owner architecture review session: P2-E02 (Events)

> **Decided 2 December 2026 (DEC-P2-26, 05:48 UTC).** The owner confirmed P2-E02 **PASS at the architecture-design level** on merge commit `eea6bde` ([record](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-26--owner-confirmation-of-p2-e02-p2-e04-p2-e17-and-p2-e21)). The text below is the preparation record and is kept unchanged.

> **Corrected revision for your formal review (DEC-P2-24, 30 November 2026).** On 30 November at 13:30 UTC you accepted the recommended directions for this criterion, with the requirement to apply and verify the corrections before any verdict changes. They are recorded as [DEC-P2-24](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-24--owner-review-directions-for-e02-e04-e21-e17-e18-and-e14) and applied to the sources in section 6, whose hashes now identify the corrected files. O-E02-2 confirms DEC-P2-23. Section 5 stays empty: DEC-P2-24 is your direction, not your review verdict, and this criterion stays **BLOCKED** until you formally review the corrected revision. The [corrected acceptance package](PHASE-02_DEC-P2-24_Corrected_Acceptance_Package.md) lists every change.

**Prepared 30 November 2026 for Mark Allen Gbalazeh**, acting as architecture reviewer under DEC-P2-01. This is a **preparation pack**, not a review. It holds no signature or finding of yours and changes no verdict. P2-E02 stays **BLOCKED** and the gate count stays **9 PASS / 14 BLOCKED / 0 FAIL** until you review the exact revision below and record your decision. Phase 3, staging and production are unchanged.

## Revision under review

The revision is the merge commit of the pull request that adds this pack. It also carries the F-E02-1 role correction proposed as DEC-P2-23 and the F-E02-3 documentation banner. Its SHA exists only after merge, so name it in your decision. The file hashes in section 6 identify the content whatever the commit.

**What P2-E02 requires** (approved amendment, DEC-P2-15-A): the Events ADR and ERD, reservation locks, signed Finance interfaces, late-success, refund and check-in transitions, and a scenario table. Pass condition: only a verified Finance fact can issue a ticket, expiry never implies payment failure, and there is no offline admission. Runtime proof is due in Phase 6 (#319, #320) and Phase 10 (#155).

**How to use this pack.** For each item in section 1, record ACCEPT, ACCEPT WITH CONDITION or REJECT. Then decide the open choices in section 3. Items marked **Later runtime** are already placed at later gates by DEC-P2-15-A; you confirm the placement and do not test them now. Decisions already approved (H, J, GD-01 to GD-05, DEC-P2-11, DEC-P2-21, DEC-P2-22) are not asked again.

## 1. Decisions you assess

**Scope as measured on this revision:** 85 Events operations in DOC-205, all `planned` (36 reads, 49 writes, every write with `P2Idempotency`); 10 internal Events operations (9 planned service-only reads, 1 local); 15 catalogue routes that Events produces or consumes, all planned (13 before DEC-P2-24, plus `refund.failed` and `dispute.resolved` from Finance).

| ID | Decision | What the design says | Where | Recommendation | Design or runtime |
| --- | --- | --- | --- | --- | --- |
| E02-1 | Bounded context | Events owns organizers, memberships, venues, event revisions and listings, inventory, reservations, orders, ticket credentials, check-in and operational refund requests. Own schema and roles; no cross-schema reads, writes or foreign keys. Finance owns every monetary journal, provider, confirmation and reconciliation; Events keeps only immutable pricing and Finance ids as operational evidence | [ADR-EVT-001](../../adr/ADR-EVT-001_Events_and_Ticketing_Bounded_Context_PROPOSED.md) current decision; [ERD](../../architecture/events/EVT-ERD_PROPOSED.md) | ACCEPT | Design now. Later runtime: schema isolation (DR-EV-06) |
| E02-2 | Organizer authority | Membership is resolved per organizer, and per event for check-in staff, on every call. Roles are `owner`, `manager` and `checkin` (EV-R-005). Non-entitled lookups answer 404. Moderators and administrators cannot be members. Of the 35 member-scoped operations: owner/manager 20, owner only 8, owner/manager on 5 reads, owner/manager/checkin 2 | DOC-205 `membership_any`; `/organizers/{id}/members/{member}` (line 12966) | ACCEPT, with F-E02-1 corrected (section 2) | Design now. Later runtime: authorization matrix tests |
| E02-3 | Privileged review | 30 console operations, all with MFA: 27 for moderators or administrators and 3 (grant list, create and, since DEC-P2-24, revoke) for administrators only. The 20 review-queue operations need a scoped grant: `organizer_review`, `event_review`, `refund_review`, `dispute_review` or `fraud_review` (4 each). The 7 enforcement operations (organizer restrict, suspend and restore; event suspend, restore and cancel; cancellation list) rely on the moderator role, MFA and step-up without a grant, which matches the Advertising suspension pattern. A reviewer can have no current or past membership of the organization and cannot review their own submission. Organizer registration uses the `organizer_registration` entitlement | DOC-205 `/admin/*` Events operations; `/admin/event-grants` (line 19519) | ACCEPT WITH CONDITION: F-E02-4 (section 2) | Design now |
| E02-4 | Step-up actions | 15 operations require single-use Identity step-up bound to the action digest: member role change and removal, organizer close, event cancel (organizer and admin), refund claim and decision, organizer restrict, suspend and restore, event suspend and restore, and event grant list, create and delete | DOC-205 `step_up` | ACCEPT | Design now. Later runtime: Identity step-up (#140) |
| E02-5 | Lifecycles | Organizer: pending_verification, verified, restricted, suspended, closed. Event: draft to completed with review, revision and cancel rules. Reservation: active, converted, released, expired (cannot revive). Order: pending_payment, paid, expired, cancelled, refund_pending, partially_refunded, refunded, exception. Ticket: issued, admitted, revoked, refunded. Clients never send a state | DOC-205 `x-resource-lifecycles` (line 48618) | ACCEPT | Design now |
| E02-6 | Inventory and reservation | Lock the event row, then ticket types by UUID. A database check stops sold plus reserved from exceeding the total or going negative. Expiry runs inline on every reserve or buy, and the job only tidies counters. Hold time is the sandbox 600 s (DEC-P2-11) | ADR-EVT-001; policy `events.reservation_seconds` | ACCEPT | Design now. Later runtime: concurrency and last-ticket race tests (#319) |
| E02-7 | Ticket issuance | A ticket is issued only from `kolovibe.finance.payment.succeeded.v1`, under the inventory lock, with inbox deduplication in the same transaction. A redirect or app return only triggers a status poll. The order lifecycle has no failed state, so after `payment.failed` the order stays `pending_payment` until the hold expires or the buyer cancels. Expiry releases the hold and is never read as a payment failure | DOC-205 order lifecycle; catalogue Finance to Events routes | ACCEPT | Design now. Later runtime: Finance sandbox saga (#320) |
| E02-8 | Late payment | A payment that succeeds after expiry or cancel moves the order to `exception` and starts a refund. It never re-acquires inventory. This replaces DR-EV-24's proposed re-acquire and the historical state diagram (F-E02-3) | DOC-205 order rules; ADR-EVT-001 | ACCEPT (already the approved structure; confirm only) | Design now |
| E02-9 | Cancellation and refunds | Cancelling an event commits the state and `event.cancelled` to the outbox. Finance then runs resumable refunds and records every refund obligation first. Individual refunds go from Events to Finance through signed `POST /internal/finance/refund-requests` (line 34626). Events learns completion from `refund.settled`. There is no atomic cross-service refund | Catalogue `event.cancelled`, `refund.settled`; FIN accounting design (line 206) | ACCEPT WITH CONDITION: F-E02-2 (section 2) | Design now. Later runtime: refund saga (#320) |
| E02-10 | Check-in | Online only. The QR holds a signed, event-scoped ticket credential with expiry and key id and no personal data. Admission is one conditional update, so a repeat scan returns `already_admitted` with no second effect. Revoked or refunded tickets never admit. Assigned staff see no buyer identity or Finance data. **No offline admission** (ADR Decision 7 keeps the offline model unbuilt and unapproved) | `/events/{event}/checkin` (line 16692); ticket lifecycle | ACCEPT | Design now. Later runtime: double-scan race tests (#319) |
| E02-11 | Public discovery | 4 anonymous reads (`/event-categories`, `/events`, `/events/{event}`, `/events/{event}/ticket-types`) return the public projection only: no account ids and no exact inventory. This is the E05-3 condition of DEC-P2-22 | `/events` (line 14537) | ACCEPT. The E05-3 rate limit is a runtime condition | Later runtime: rate limits at the edge |
| E02-12 | Privacy | Events takes part in erasure and export fan-out (DEC-P2-21 dead-letter rules apply). Operational personal data is anonymized, subject to approved financial and legal exceptions; Finance retention is independent | Catalogue privacy routes; ADR-EVT-001 | ACCEPT | Design now. Later runtime: privacy fan-out tests |

## 2. Findings from preparation

| ID | Severity | Finding | Status |
| --- | --- | --- | --- |
| F-E02-1 | Low to medium | Shared invitation and member schemas let an organizer invite or hold `analyst`, which EV-R-005 does not approve. Five organizer reads granted it, and the organizer view could not represent it. They also let an advertiser hold `checkin`, which AD-R-005 does not approve; no operation granted it | **Corrected as DEC-P2-23**, effective with the merge of PR #347 and confirmed by you as O-E02-2 under DEC-P2-24: the schemas are split into organizer and advertiser variants and `analyst` is removed from the 5 organizer reads. Tests enforce the split |
| F-E02-2 | Medium | Finance tells Events about `dispute.opened` (with a hold id) and `refund.settled`, but nothing tells Events when a dispute is resolved or a refund fails. An order could stay `refund_pending` and a dispute hold could stay in place with no terminal fact | **Applied under DEC-P2-24 (O-E02-1 a).** Two planned signed domain-v1 routes, `kolovibe.finance.refund.failed.v1` and `kolovibe.finance.dispute.resolved.v1`, with strict schemas; catalogue `transport.finance_to_events_outcomes` sets duplicate, delayed, reordered and contradictory handling and durable recovery; the order lifecycle moves a failed refund to `exception`. Delivery tests NOT RUN |
| F-E02-4 | Low | `DELETE /admin/event-grants/{id}` allows moderators, while listing and creating event grants is administrator-only, and Finance grant revocation is administrator-only. A moderator could remove another reviewer's grant and so steer who reviews a queue | **Applied under DEC-P2-24 (O-E02-3 a).** `DELETE /admin/event-grants/{id}` is administrator-only, with MFA, step-up and audit; a grant held by another administrator can be revoked |
| F-E02-3 | Low (documentation) | The 25 November state-machine document still showed a late capture re-acquiring inventory and an Events-owned payments ledger, which conflict with DOC-205 and ADR-EVT-001 | **Corrected in this PR**: a current-authority banner names the superseded parts. No decision changed |

## 3. Open design choices (your decision is needed)

| ID | Choice | Options | Recommendation |
| --- | --- | --- | --- |
| O-E02-1 | Terminal Finance facts for Events (F-E02-2) | (a) Add two planned routes, Finance to Events: `kolovibe.finance.dispute.resolved.v1` (dispute id, hold id, outcome: upheld, rejected or withdrawn) and `kolovibe.finance.refund.failed.v1` (refund id, failure class). Events then releases or applies the hold and moves the order to `exception` on a failed refund; (b) Events polls Finance through a new internal read; (c) leave it to manual reconciliation | **(a).** It matches the existing signed domain-v1 pattern, keeps Finance the only monetary authority, and gives every saga step a terminal fact. It would be added as a catalogue change under its own decision |
| O-E02-3 | Who may revoke event reviewer grants (F-E02-4) | (a) Administrators only, matching grant creation and Finance revocation; (b) keep moderators, but only for their own grant; (c) keep as is | **(a).** Grant changes stay with the role that issues them, and revocation is audited and stepped up as now |
| O-E02-2 | DEC-P2-23 role correction (F-E02-1) | (a) Approve the split as made in this PR; (b) approve organizer `analyst` as a new requirement instead; (c) reject | **(a).** It follows the approved requirements and narrows access |

**Policy values that stay configurable and are not E02 design decisions:** DR-EV-10 to DR-EV-16, DR-EV-20, DR-EV-21, DR-EV-25 and DR-EV-26 (organizer registration and verification, team limits, suspension, publication review, lists, visibility, currency, fees and tax, buyer refund rules, cancellation and postponement), plus provider selection DR-EV-22. They need owner, legal or accounting values before live activation (#304, #141, #136), not before this design review.

## 4. Scenario table (required by the amended criterion)

Each row is derived from the canonical sources named in section 1. None of them has been run.

| # | Scenario | Designed outcome | Source |
| --- | --- | --- | --- |
| S1 | Buyer reserves, orders, Finance confirms payment | Reservation converts once; order `paid`; tickets `issued` in the same transaction as the inbox record; `ticket.issued` goes to Identity | E02-6, E02-7 |
| S2 | Two buyers race for the last ticket | Row locks serialize; one reservation succeeds; the other gets a sold-out conflict; the database check is the backstop | E02-6 |
| S3 | Reservation expires with no payment | Hold released once; order `expired`; no failure is inferred and nothing is charged | E02-6, E02-7 |
| S4 | Finance reports `payment.failed` | No ticket; the hold runs to expiry or the buyer cancels while `pending_payment` | E02-7 |
| S5 | Payment succeeds after expiry or cancel | Order `exception`; refund requested from Finance; no inventory re-acquired, so no oversell | E02-8 |
| S6 | Duplicate or replayed `payment.succeeded` | Inbox deduplication by producer, event id and digest; no second issuance. A changed body with the same id is an integrity conflict | E02-7; E06-8 |
| S7 | Client sends a redirect "success" | Only a status poll; the order does not change | E02-7 |
| S8 | Organizer cancels a published event with sold tickets | Step-up and reason required; state and `event.cancelled` commit together; Finance records every refund obligation and refunds asynchronously; tickets cannot admit once refunded or revoked | E02-4, E02-9 |
| S9 | Buyer refund request, outside the rule | Goes to `refund_review` by a reviewer who is not the requester, with step-up; an approved refund is sent to Finance through the signed internal request | E02-3, E02-9 |
| S10 | A refund fails at the provider | Finance sends `refund.failed`; the refund request becomes `failed` and the order `exception`, a recoverable terminal outcome resolved only by a new authorized refund request or a Finance correction | O-E02-1 (DEC-P2-24) |
| S11 | Finance opens and resolves a dispute | Events applies the hold on `dispute.opened`. On `dispute.resolved`, `rejected` or `withdrawn` releases the hold and `upheld` keeps it and moves the order to `exception` for Finance reconciliation. A duplicate, stale or contradictory outcome is never applied automatically | O-E02-1 (DEC-P2-24) |
| S12 | The same ticket is scanned twice | First scan admits through the conditional update; the second returns `already_admitted` with no second effect | E02-10 |
| S13 | Check-in staff scan at an event they are not assigned to | 404 or refusal; the staff member sees no buyer data | E02-2, E02-10 |
| S14 | A revoked or refunded ticket is scanned | Refused and recorded; never admitted | E02-10 |
| S15 | Venue loses connectivity | Admission is unavailable; no offline admission exists | E02-10 |
| S16 | Anonymous discovery | Public projection only: no account ids, exact stock or purchaser data | E02-11 |
| S17 | A removed member calls an organizer endpoint | Membership is checked live, so the call gets 404 | E02-2 |
| S18 | The buyer asks for erasure | Events anonymizes operational personal data subject to the financial and legal exceptions, and confirms to Identity | E02-12 |

## 5. Your decision record (empty until you supply it)

| Field | E02 |
| --- | --- |
| Reviewer and role | |
| Exact commit and file hashes reviewed | |
| Review date (UTC) | |
| Verdict (PASS / FAIL / BLOCKED) | |
| Items accepted, conditioned or rejected | |
| Open choices O-E02-1 to O-E02-3 | |
| Findings and severity | |
| Conditions and due gate | |
| Signature or decision reference | |

Once you send your decision in words, it will be recorded as a DEC-P2 entry and any accepted choice will be applied. The verdict will only be re-evaluated after that. If a source changes as a result, the hashes change and the record will name the post-change revision.

## 6. Files and hashes for this revision

| Item | Path | SHA-256 |
| --- | --- | --- |
| Canonical OpenAPI, version 1.4.0-review | `docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml` | `eb6466214dddd8c10127707b8f2db9b8709a15fe7976ea5a6a6cf9530e91ab3d` |
| Canonical event catalogue, version 1.4.0-review | `packages/contracts/events/catalogue.yaml` | `6fcc7c84d66c5f70e19c45582f48465eb52cd5ac4e5c21e7bc171c47ac15e28d` |
| Provisional policy | `docs/architecture/PHASE-02_Provisional_Policy.yaml` | `73a4d85f8aee3e4a0926ccf8d891b3bcdd663d9e44674c381b5bc6816a65bed9` |
| Events ADR | `docs/adr/ADR-EVT-001_Events_and_Ticketing_Bounded_Context_PROPOSED.md` | `f6107c7172f092ac9ff65c77c20015d25e514234a268d2f2f1b2f2876429c47e` |
| Events ERD | `docs/architecture/events/EVT-ERD_PROPOSED.md` | `04a232ae30a7e29ad77afeaa020367f147f27dc02ada907535f1ffde3376a8bf` |
| Events state machines (with F-E02-3 banner) | `docs/architecture/events/EVT-Journeys_and_State_Machines_PROPOSED.md` | `f05d9ab06ff409b6178df308a75ced584e69c748c3655e7e5c57e6d7b060087d` |
| Events requirements | `docs/requirements/EVT-Requirements_PRD_SRS_PROPOSED.md` | `d02fa1a7482a7e7c82a6b9f3a1076fd41b18e4d03d5627d9bdd634bde83838b0` |
| Finance accounting design (Events terms, line 206) | `docs/architecture/finance/FIN-Accounting_Design_PROPOSED.md` | `968714e1dbfb3f9c6171a1f089e3daa7d88da801317557e5a59640adcab3fbd3` |

If any of these files changes before you record your decision, the hashes no longer match and this pack must be refreshed.

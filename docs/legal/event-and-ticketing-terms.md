DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Event and Ticketing Terms (draft for counsel)

## Open questions for counsel

1. Is KoloVibe the seller of the ticket, the organizer's agent, or a marketplace? The answer decides who owes refunds, consumer duties and tax, and how the 5% commission (DEC-P2-11 sandbox default) is characterized.
2. Does a 5% commission on ticket face value, with tax and fee treatment pending (provisional policy `events.commission_basis`), require any disclosure or licence?
3. Holding organizer funds until 7 days after the event (DEC-P2-11 sandbox default) may be regulated as holding customer money or as a payment service. Section 20.2 of the CBL e-Payment Regulations of 2020 says payment service operators may not hold customer funds, and the Mobile Money Regulations of 2014 require float in trust accounts ([S-LR-4](sources.md)). Does either apply if a licensed provider collects the money for KoloVibe?
4. What liability may KoloVibe exclude for an event's safety, quality or cancellation?
5. Is the platform fee lawfully non-refundable on a buyer's own refund request, while an organizer cancellation refunds it in full (DEC-P2-27 O2)?
6. Apple 3.1.3(e) does not name event tickets. FP-PAY requires written App Review confirmation before submission. Counsel should review that confirmation.

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice. **Ticket sales are not available.** Events runs behind closed capability flags. Ticket payments use the Finance sandbox simulator only (`services/finance/service/payments.py`). Ticket sales stay disabled until EA-01 and EA-06 (DEC-P2-26) |
| Qualified reviewer required | Counsel; independent accountant (EA-01) for commission, settlement and tax |
| Repository sources | [Decision H](../governance/Owner_Decisions_A-J_2026-11-25.md); [DEC-P2-11, DEC-P2-23, DEC-P2-24 (O-E02), DEC-P2-26](../governance/Owner_Decisions_Phase2_2026-11-30.md); [EVT requirements](../requirements/EVT-Requirements_PRD_SRS_PROPOSED.md) (EV-R-007, EV-R-011, EV-R-016, EV-R-047, EV-R-060 to EV-R-064, EV-R-074); provisional policy `events`; [refund policy](refund-policy.md) |

Sandbox defaults, which are not commercial terms: reservation 600 seconds; commission 500 basis points of ticket face value; organizer settlement 7 days after completion, subject to no unresolved dispute, reconciled funds and approved legal and accounting terms.

Decided by the owner (DEC-P2-27 O1 to O3): ticket sales are built and tested in sandbox and stay off at the first release until their external gates pass; free events ship in the first release. Refund and dispute rules are in the [refund policy](refund-policy.md) (O2). Ticket signing keys are generated offline by the owner and rotated every 90 days; check-in opens 180 minutes before the start and closes 120 minutes after the end (O3).

## Owner decisions required

- [OWNER DECISION REQUIRED: commission, its tax and fee treatment, and settlement timing as commercial terms]
- Second-approver refund threshold: **decided, above USD 100 or LRD 20,000 (starting value)** (O2)
- [OWNER DECISION REQUIRED: organizer verification evidence]

---

## Draft text

### 1. Organizers

Only verified organizers can publish events. Organizer teams have the roles owner, manager and check-in (DEC-P2-23). Every event is reviewed before publication. An organizer may be restricted, which stops new events while existing sales continue, or suspended, which hides events and pauses sales. Each measure has a reason code, a notice and an appeal route. Suspension does not automatically cancel paid tickets.

### 2. Event details

Each event states its title, description, category, venue, start and end times (shown in Africa/Monrovia time by default), capacity and refund policy. The organizer is responsible for the event and for the accuracy of its details. [COUNSEL: liability allocation between organizer and KoloVibe.]

### 3. Buying a ticket

When ticket sales are available, choosing tickets reserves them for [OWNER DECISION REQUIRED: reservation time, sandbox default 10 minutes]. A ticket is issued only after KoloVibe's Finance service confirms the payment. A late payment never takes back inventory released in the meantime. The price shown at checkout includes [COUNSEL and OWNER: whether the commission or fees are shown separately].

### 4. Tickets and admission

Tickets, including tickets for free events, are digital and shown in the app with a secure QR credential. They cannot be transferred, gifted or resold. Each ticket admits once. Check-in is online only and is open from 180 minutes before the event starts until 120 minutes after it ends. A refunded or revoked ticket cannot be admitted.

### 5. Cancellation and refunds

If the organizer cancels an event, every paid ticket is revoked and refunded in full, including the platform fee, automatically. Each event states its refund policy before you buy: either no refunds, or refunds until a stated time at least 24 hours before the start. The platform fee is not refunded when you ask for a refund yourself. See the [refund policy](refund-policy.md).

### 6. Payments to organizers

When available, money for an event is paid to the organizer after the event, less the commission, [OWNER DECISION REQUIRED: settlement timing, sandbox default 7 days after completion], provided there is no unresolved dispute and the funds are reconciled. KoloVibe's Finance service keeps the only monetary record. See the [payment and payout policy](payment-and-payout-policy.md).

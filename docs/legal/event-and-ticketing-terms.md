DRAFT — REQUIRES QUALIFIED LEGAL REVIEW — NOT APPROVED

# KoloVibe Event and Ticketing Terms (draft for counsel)

## Open questions for counsel

1. Is KoloVibe the seller of the ticket, the organizer's agent, or a marketplace? The answer decides who owes refunds, consumer duties and tax, and how the 5% commission (DEC-P2-11 sandbox default) is characterized.
2. Does a 5% commission on ticket face value, with tax and fee treatment pending (provisional policy `events.commission_basis`), require any disclosure or licence?
3. Holding organizer funds until 7 days after the event (DEC-P2-11 sandbox default) may be regulated as holding customer money or as a payment service ([S-LR-4](sources.md), UNVERIFIED). Is it?
4. What liability may KoloVibe exclude for an event's safety, quality or cancellation?
5. Apple 3.1.3(e) does not name event tickets. FP-PAY requires written App Review confirmation before submission. Counsel should review that confirmation.

## Status and reconciliation

| Item | Value |
| --- | --- |
| Status | Draft. Not approved, not legal advice. **Ticket sales are not available.** Events runs behind closed capability flags. Ticket payments use the Finance sandbox simulator only (`services/finance/service/payments.py`). Ticket sales stay disabled until EA-01 and EA-06 (DEC-P2-26) |
| Qualified reviewer required | Counsel; independent accountant (EA-01) for commission, settlement and tax |
| Repository sources | [Decision H](../planning/Owner_Decisions_A-J_2026-11-25.md); [DEC-P2-11, DEC-P2-23, DEC-P2-24 (O-E02), DEC-P2-26](../governance/Owner_Decisions_Phase2_2026-11-30.md); [EVT requirements](../requirements/EVT-Requirements_PRD_SRS_PROPOSED.md) (EV-R-007, EV-R-011, EV-R-016, EV-R-047, EV-R-060 to EV-R-064, EV-R-074); provisional policy `events`; [refund policy](refund-policy.md) |

Sandbox defaults, which are not commercial terms: reservation 600 seconds; commission 500 basis points of ticket face value; organizer settlement 7 days after completion, subject to no unresolved dispute, reconciled funds and approved legal and accounting terms; full ticket refund on cancellation under approved terms.

## Owner decisions required

- [OWNER DECISION REQUIRED: commission, its tax and fee treatment, and settlement timing as commercial terms]
- [OWNER DECISION REQUIRED: second-approver refund threshold (DR-EV-27)]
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

Tickets are digital and shown in the app with a secure QR credential. They cannot be transferred, gifted or resold. Each ticket admits once. Check-in is online only. A refunded or revoked ticket cannot be admitted.

### 5. Cancellation and refunds

If an event is cancelled, every paid ticket is revoked and refunded in full, including any fee, automatically. Other refunds follow the event's refund policy and the [refund policy](refund-policy.md).

### 6. Payments to organizers

When available, money for an event is paid to the organizer after the event, less the commission, [OWNER DECISION REQUIRED: settlement timing, sandbox default 7 days after completion], provided there is no unresolved dispute and the funds are reconciled. KoloVibe's Finance service keeps the only monetary record. See the [payment and payout policy](payment-and-payout-policy.md).

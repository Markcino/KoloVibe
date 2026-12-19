# Finance — accounting design (proposed)

> Phase 2: current ownership and approved decision precedence are in [the ownership review](../PHASE-02_Data_Ownership_Review.md). Finance alone owns monetary ledger/provider adapters; Decision J uses Points snapshots as relative allocation weights, never redemption. Conflicting historical text below is superseded. Detailed accounting/policy review remains pending.

**Status: PROPOSED — not approved, and not accounting advice.** 25 November 2026. This is the F1 design. **It must be reviewed and signed by a qualified independent accountant (DR-FIN-04) before implementation.** The charts, templates and rules below are *structure*. **No financial value is stated or implied** (no rate, share, reserve, threshold, period length, fee or tax); every value is an unset policy parameter that an approved policy version must supply.

## 1. Principles

1. **One book of record.** The Finance service owns the only monetary ledger. No other service holds balances or journals (DR-FIN-02).
2. **Double-entry, append-only.** Every transaction is a journal of postings whose debits equal credits per currency. Journals and postings are never updated or deleted; mistakes are reversed by contra-journals that reference the original.
3. **Derived balances.** Balance = sum of postings. Any stored balance is a projection that a verification job proves equal to the sum; the projection is never authoritative.
4. **Exact arithmetic.** No binary floating point anywhere. Calculation uses decimal arithmetic with an explicit precision and rounding rule; posted amounts are integer minor units.
5. **Policy-driven.** Every rule that has a value comes from an immutable, approved, versioned policy. Every calculation records the policy version ids and content hashes it used.
6. **Deterministic and reproducible.** The same inputs and policy produce byte-identical outputs; each run carries a hash that a re-run must reproduce.
7. **Events, not shared tables.** Producers emit signed business events; Finance consumes them through an idempotent inbox. Finance does not read other services' tables and they do not read Finance's.
8. **Points are not money.** Decision J requires a period-final, immutable eligible-Points snapshot as relative weights. Finance validates its source, period, version and hash through the canonical event/read contract. No cash conversion rate, redemption, cross-service SQL join or Points monetary posting exists.
9. **Sandbox and live are different books.** Nothing moves between them.

## 2. Currency and numeric representation

| Item | Rule |
| --- | --- |
| Currency | ISO 4217 code on every account, journal and posting; a currency table records the minor-unit exponent. Only currencies approved by DR-FIN-10 exist |
| Stored amounts | `amount_minor` as signed 64-bit integer in the currency's minor unit; postings are always positive with an explicit debit or credit side |
| Inputs with fractions | Producers send decimal strings or integer operational units, never fractional JSON numbers. Advertising supplies immutable billable quantities and pricing-policy references; Finance alone validates pricing, currency exponent and invoice rounding under the approved policy. Operational estimates are not monetary authority |
| Calculation | Python `Decimal` with a fixed context (precision 38; invalid-operation, overflow and division-by-zero traps enabled) and PostgreSQL `NUMERIC`; the rounding mode is a **policy parameter** (`rounding_rule`), never a default |
| API and client | Amounts are decimal strings plus a currency code. The Flutter app parses them into an integer-backed `Money` type; `double` is forbidden for money by a lint and a test |
| Mixed currency | A journal has exactly one currency per posting group and must balance within each; a posting whose currency differs from its account's is refused |
| Conversion | None unless DR-FIN-10 approves an FX policy; then the rate source, timestamp and rounding are recorded on a dedicated conversion journal |
| Zero and negative | A posting is strictly positive; a negative effect is the opposite side |

## 3. Chart of accounts (illustrative; needs independent sign-off)

| Code | Account | Type | Sub-ledger key |
| --- | --- | --- | --- |
| 1100 | Bank / cash held (sandbox bank in a sandbox book) | asset | bank account |
| 1200 | Source receivable | asset | revenue source |
| 1300 | Payment-processor receivable (ticket captures) | asset | processor |
| 2100 | Creator and business payable (released) | liability | payee |
| 2150 | Payable held (withheld) | liability | payee, hold reason |
| 2200 | Ticket proceeds payable to organizers | liability | organizer |
| 2300 | Revenue-share reserve | liability | policy version |
| 2400 | Refunds payable | liability | order |
| 2900 | Payout clearing | liability/clearing | payout |
| 4100 | Revenue: network advertising | revenue | source |
| 4200 | Revenue: direct-sold advertising | revenue | advertiser invoice |
| 4300 | Revenue: sponsorship | revenue | — |
| 4400 | Revenue: ticket platform fees | revenue | event |
| 5100 | Revenue-share expense | expense | policy version |
| 5900 | Adjustments and write-offs | expense | reason code |

Account creation and changes need the independent approver. A payee, advertiser, organizer or source is a sub-ledger key, not a separate service.

## 4. Revenue source classification, recognition and shareability

**Source classes (each a stored classification with owner-approved flags):** `network_advertising`, `direct_advertising`, `sponsorship`, `ticket_platform_fee`, `ticket_face_value`, `refund_or_chargeback`, `other`.

| Concept | Definition |
| --- | --- |
| **Recorded** | A revenue record exists from a verified source (a provider statement line or a signed business event) with a provider reference |
| **Recognized** | The recognition rule for its class (a policy parameter, from the independent accountant) is satisfied, and the receivable and revenue postings are made |
| **Collected** | Cash is matched to it (a bank or provider settlement line) |
| **Reconciled** | Source statement, ledger and cash agree under the explicitly approved tolerance; no default tolerance is invented. Missing policy blocks reconciliation closure |
| **Shareable** | Recognized **and** collected **and** reconciled **and** its class flagged shareable **and** past any clawback window the policy sets. Only shareable revenue can enter a pool. This restates the approved principle (BR-010): no pool from estimates or impressions |

`ticket_face_value` is a liability to organizers and is **structurally unshareable**: the posting template credits 2200, not a revenue account. Whether any other class is shareable is DR-FIN-11.

## 5. Policy versions and the allocation engine

### 5.1 Policy objects

A `policy_version` has `kind` (`recognition`, `sharing`, `eligibility`, `holds`, `payout`, `adjustment_authority`, `rounding`, `statements`), a canonical JSON `parameters` document, a `content_hash`, an `environment` (`sandbox_fixture` or `live`), a status and links to author, approver and independent-approver evidence. Statuses: `draft → submitted → approved → superseded`. Rules:

- Immutable after `submitted`; a change is a new version.
- `approved` requires **author ≠ approver**, the independent accountant's evidence reference, and an `effective_from` strictly after approval (no retroactive effect).
- Every parameter is **required with no default**. In `draft` any may be `null`; `approved` requires every parameter non-null or explicitly `not_applicable` with a justification code. The engine **refuses to run** with a null parameter (`parameter_not_approved`).
- `sandbox_fixture` versions can be used only in sandbox books and can never be approved for a live book. Test fixtures contain obviously artificial values, are labelled non-policy, and are not recommendations.

### 5.2 Parameters the sharing policy must supply (all unset in this design)

`shareable_classes`, `recognition_lag`, `clawback_window`, `period_type`, `close_lag`, `pool_formation` (how shareable revenue becomes a distributable pool: share, cost deductions), `reserve_rule`, `allocation_basis` (basis provider id and version), `eligibility_definition` (id and version), `hold_rules`, `rounding_rule`, `minimum_allocation` (or `not_applicable`), `currency_rule`.

### 5.3 Allocation run (deterministic specification)

Inputs, all fixed and hashed before calculation: the sharing policy version; the period; a **ledger cut-off** (the highest ledger sequence number included, so the revenue figure is a snapshot, not "now"); the basis dataset (period-final, immutable, with its hash, from the basis provider); the eligibility snapshot (signed, as-of time and hash). Steps, per currency:

1. `R` = sum of shareable revenue postings up to the cut-off (integer minor units to `Decimal`).
2. Pool and reserve by the policy's `pool_formation` and `reserve_rule` using exact `Decimal` arithmetic; results rounded **once** by `rounding_rule` to minor units.
3. Weights `w_i` = integer basis units of each eligible payee (ineligible payees are listed with a reason code and excluded).
4. Raw share `x_i = D × w_i / Σw` in `Decimal` (precision 38). Floor each to minor units; distribute the remaining minor units one each by **largest fractional remainder, ties broken by ascending payee id**, so that `Σ allocations = D` exactly. (The tie and remainder rule is itself part of `rounding_rule`, so it is approved, not assumed.)
5. Apply `minimum_allocation` and `hold_rules` from the policy, producing **released** and **held** portions with reason codes.
6. Output rows are ordered by payee id; `run_hash` = SHA-256 over canonical serialization of: policy hash, period, cut-off, basis hash, eligibility hash, and every output row.

Required properties (tests): determinism (a re-run reproduces `run_hash`), input-order independence (shuffled basis rows give the same result), conservation (`Σ outputs = distributable`, per currency), no float anywhere, monotonic (more weight never gives less, absent minimum rules), and a refusal if any parameter, basis, eligibility snapshot or policy approval is missing. A run is `computed → reviewed → approved → posted`; posting creates journals (template T5), is idempotent per run, and the run is immutable afterwards.

### 5.4 Reversals and adjustments of allocations

A mistake found after posting is corrected by a *correction run* in the current open period that references the original run and posts contra and replacement journals; closed periods are never edited. A payee dispute, a fraud finding or a source clawback follows the adjustment path (§8).

## 6. Posting templates (illustrative)

D = debit, C = credit; each balances per currency. Needs independent sign-off.

| Template | Trigger | Postings |
| --- | --- | --- |
| T1 Revenue recognized | verified source line meets recognition rule | D 1200 source receivable; C 4xxx revenue (by class) |
| T2 Cash collected | bank or settlement line matched | D 1100 bank; C 1200 receivable |
| T3 Ticket capture | Finance-verified provider capture and retrieve agreement; Events supplies authoritative order/pricing references only | For face value F and approved platform fee V: D 1300 F+V; C 2200 F; C 4400 V. Fee recognition timing remains an accountant decision; if not earned, use an accountant-approved deferred-revenue account rather than 4400 |
| T4a Refund obligation | Authorized partial/full refund under the captured policy, locked against original capture and all pending/settled refunds | D 2200 refundable face portion; D original fee revenue/deferred account for refundable fee portion; C 2400 total refund obligation. Non-refundable fees are not silently reversed; source policy must identify each component |
| T4b Refund cash settlement | Finance-verified provider outcome and matched source statement | D 2400 refund obligation; C 1300 if the provider offsets unsettled receivable, or C 1100 if verified cash was debited. Exactly one funding source, chosen from actual settlement evidence; ambiguity enters reconciliation exception |
| T4 Sandbox ticket refund (issue 319, `finance.ticket_refund_settled.v1`) — **PROPOSED, pending the independent accounting review (EA-01)** | Finance-verified sandbox simulator settlement of a refund Finance accepted from Events and priced itself (unit prices from the digest-bound pricing snapshot, bounded by the original capture and every refund not failed) | D 2200 `organizer_payable` (face value of the named tickets); D 4400 `platform_fee` (zero on a buyer request; the remaining fee once on an organizer cancellation, DEC-P2-27 O2); C 1300 `refund_total`. T4a and T4b collapsed into one journal for the sandbox only, because the simulator settles at once against the unsettled receivable; a real provider needs separate T4a/T4b. An organizer-borne fee on a partial refund is refused (`refund_allocation_not_approved`) until the accountant decides who bears it |
| T5 Allocation posted | approved run | D 5100 total approved pool expense; C 2100 released; C 2150 held; C 2300 reserve. Released + held = distributable D; D + reserve = pool expense. Accountant must approve reserve liability classification and expense recognition |
| T6 Hold released | approved release | D 2150; C 2100 |
| T7 Payout submitted | provider accepted | D 2100 payable; C 2900 clearing |
| T8 Payout settled | verified provider settlement | D 2900; C 1100 bank |
| T9a Submitted payout fails before cash settlement | Verified provider failure, original T7 clearing still outstanding | D 2900; C 2100 restores payable, once. An unknown/timeout result never restores payable speculatively |
| T9b Settled payout cash is returned | Verified bank/provider return after T8 and reconciliation | D 1100 returned cash; C 2100 restored payable, once. Fees/losses use separate approved components; never debit an already-cleared 2900 balance |
| T10 Adjustment | two approvers | D/C per reason template; always includes 5900 or the corrected account |
| T11 Reversal | any journal | exact contra; links `reverses_journal_id`; unique per original |

## 7. Transaction lifecycles and idempotency

| Transaction | Lifecycle (server-controlled) |
| --- | --- |
| Revenue record | `recorded → recognized → collected → reconciled` (or `disputed`, `written_off` with approvers) |
| Allocation run | `computed → reviewed → approved → posted` (or `rejected`, `superseded`) |
| Hold | `placed → released` (release approved) or `converted_to_adjustment` |
| Adjustment | `prepared → approved_1 → approved_2 → posted` (or `rejected`) |
| Payout | `requested → eligibility_checked → pending_approval → approved_1 → approved_2 → ready_for_release → releasing → submitted → settled` or `failed` or `returned`; `cancelled` before approval |
| Reconciliation run | `open → matched → exceptions_open → resolved → closed` |
| Period | `open → closing → closed` (no reopen) |

**Idempotency, by layer:** every command carries an `Idempotency-Key` (replay returns the stored answer; reuse with another body is refused); journals have a unique `idempotency_key`; business events are unique on `(source_service, source_event_id)`; provider notifications are unique on `(provider, provider_event_id)`; the provider call for a payout uses the payout id as its idempotency key; allocation posting is unique per run; reversals are unique per original journal. Each posting is committed in the **same transaction** that records the inbox row, so a redelivered event cannot post twice.

## 8. Adjustment authorization

Every adjustment has a reason code from an approved list, an evidence reference (not free text), a preparer, **two distinct approvers**, none of whom may be the preparer or the affected payee, and posts only after the second approval. The design contains **no amount threshold** (none is approved); if the owner wants a different count by size, that is a policy parameter. Clawbacks after payout follow DR-FIN-20 (offset, negative balance or write-off) and are adjustments, never edits.

## 9. Reconciliation model

Three-way, per source and period, using provider references:

| Comparison | Outcomes recorded |
| --- | --- |
| Source statement lines ⇄ ledger revenue/receivable postings | `matched`, `missing_in_ledger`, `missing_in_source`, `amount_mismatch`, `currency_mismatch`, `duplicate_reference` |
| Ledger receivable ⇄ cash (bank or settlement) | `collected`, `uncollected_aged`, `over_collected` |
| Payout ledger ⇄ provider payout statement | `settled`, `in_flight_aged`, `failed_unposted`, `unknown_at_provider` |

Differences become **exception records** with an owner; they are resolved only through the adjustment or write-off path (two approvers); **reconciliation never edits ledger facts and never auto-corrects**. A period cannot close while exceptions are open unless the approved policy lists a tolerance or the owner-approved exception waiver is recorded. Sandbox sources provide statements with injectable discrepancies for tests.

## 10. Provider interfaces (no real implementation)

| Interface | Methods | Sandbox implementation |
| --- | --- | --- |
| `RevenueStatementSource` | `fetch(period)`, `verify_notification(raw, headers)` | Deterministic statements with injectable duplicates, mismatches and late lines |
| `PayoutProvider` | `create(payout_id, destination_ref, amount, currency, key)`, `retrieve(payout_id)`, `verify_notification(raw, headers)`, `cancel(payout_id)` | In-process simulator that signs notifications; modes: success, delayed, failed, returned, duplicate notification, out-of-order, forged signature, amount mismatch, unknown id |
| `BasisProvider` | `finalized(period)` → rows and hash | Points finalized eligible snapshot under Decision J; canonical `/internal/points/eligible-snapshots/{id}` plus its versioned event; fixture provider is sandbox-only |
| `EligibilityProvider` | `snapshot(period)` → signed rows and hash | Fixture provider; real ones are additive reads on Creators and Business |

Required future guard: reject a non-sandbox adapter without recorded provider/live approval and refuse a live book until approved policies exist. **Finance is not implemented; this paragraph specifies a required test, not an executed guard.**

## 11. Financial audit controls

| Control | Mechanism |
| --- | --- |
| Immutable history | Trigger rejecting UPDATE and DELETE on journals, postings, policy versions after submission, approvals, decisions; INSERT-only runtime role (DR-EV-06 model) |
| Tamper evidence | `prev_hash` and `hash` per journal and per audit event; a verification command recomputes chains and ledger sums |
| External anchor | Daily signed digest of chain heads stored outside the Finance database (DR-FIN-08) so a database owner cannot silently rewrite history |
| Complete attribution | Every state change records actor, role grant used, time, policy versions and approvers; the actor's session and MFA state are in the envelope |
| Privileged reads | Statement, payee and payout-destination reads by staff are audited (ids only) |
| Platform audit | Id-only events also reach the Audit service through the existing outbox pattern |
| Reports | Console audit reports from the hash-chained store: who created, approved, released what, and any conflicting-role attempt |
| Separation | Grants are mutually exclusive per account; conflicts are refused in code and detectable by a report |

## 12. Independent accounting review workpaper — unsigned, 28 November 2026

DR-FIN-04 requires a qualified independent accountant **before implementation**. Mark Allen Gbalazeh is the assigned review contact/coordinator; qualification and independence have not been established. This desk package neither signs nor substitutes that review. Review the exact PR revision, this accounting design, Finance ERD/state machines, canonical DOC-205/event catalogue, decision J and Finance control matrix. No real rates, tax rules, retention periods or materiality thresholds are proposed here.

| Workpaper | Reviewer procedure and required conclusion | Required acceptance evidence / engineering scenario |
| --- | --- | --- |
| AC-01 Ledger/book boundary | Confirm Finance-only books, separate sandbox/live, chart and organization/payee subledger keys; decide legal entity/book/currency approval | No journal from Events/Advertising/Points; per-book/per-currency debit=credit; prohibit cross-book posting; qualified review statement |
| AC-02 Capture/recognition | Decide principal/agent treatment, ticket liability and fee recognition timing; approve T1/T2/T3 and deferred account if needed | Captured gross = face liability + approved fee; settled cash/processor fees separately reconciled; estimates/impressions never fund pool |
| AC-03 Refunds/chargebacks | Approve T4a/T4b component allocation, fee/tax treatment and chargeback policy; distinguish request, obligation and settlement | Two simultaneous partial refunds cannot exceed refundable capture components including pending obligations; same provider event posts once; late capture after expired inventory enters refund/exception saga |
| AC-04 Currency/rounding | Approve currencies/exponents, precision/overflow bounds, rounding boundary/tie rule, residual ownership and any FX policy | Reject float/exponent/unknown currency; integer-minor storage bounds; shuffled eligible weights reproduce output; allocations + reserve conserve pool; zero-weight/missing policy refuses computation |
| AC-05 Allocation/holds | Approve expense/reserve classification, shareable classes and T5/T6; confirm Points snapshot is only a relative non-cash basis | Frozen snapshot hash, eligibility snapshot and ledger cutoff; no redemption or fixed cash/view; holds change classification without minting liability; failed eligibility gets bounded reason |
| AC-06 Payout outcomes | Approve T7/T8/T9a/T9b and handling of unknown, partially settled, failed and returned funds | Timeout does not mark failed or restore payable; provider retrieve and statement agree; return after settlement restores from actual returned cash; distinct dedupe identities for capture/refund/return |
| AC-07 Reversal/correction | Approve exact contra plus replacement in current open period and treatment of source clawback after payout | Original immutable; full reversal unique per original journal; partial component corrections have their own source identity and cumulative bounds; no reopening/rewriting closed period |
| AC-08 Reconciliation/close | Approve source completeness, cutoffs, exception classifications, tolerances and close authority | Three-way source/ledger/cash, duplicate/missing/mismatch fixtures; no auto-correction; unresolved discrepancy prevents close unless exact authorized exception recorded; no fabricated tolerance |
| AC-09 SoD/grants | Confirm maker, two approvers, releaser and payee exclusions; independent policy approval and two-administrator grant change | Current grants/session/MFA/proof checked at commit and replay; altered beneficiary invalidates approvals; no actor counts twice; grant revoke/freeze between approve and release refuses |
| AC-10 Duplicate/concurrency/crash | Inspect unique constraints and transaction boundaries in target ERD; require implementation proof before runtime acceptance | Unique source+event+digest, journal command key, allocation run and provider event; crash before/after commit/delivery and 100 concurrent duplicates; altered digest is integrity incident; inbox/effect/outbox atomic |
| AC-11 Audit/evidence/privacy | Confirm accountable access, independently anchored journal hashes and legally justified retention/holds | Staff reads audited; destination mask only; no bank/card/token in logs/events; erasure retains only legally approved minimum with restricted linkage; restore does not resurrect erased identity |

Reviewer response must identify name, professional qualification, independence/conflicts, reviewed revision/document hashes, actual date, conclusion for AC-01..11, findings with severity and owner, specific policy decisions/conditions and explicit signature/reference. Blank is **NOT RUN**, not acceptance. Implementation/runtime scenarios above remain NOT RUN in this Phase 2 design task; contract/schema tests cover only their input and authority boundaries. No production, provider or database operation follows from reviewing this package.

## Current provisional policy application — DEC-P2-05/11 (30 November 2026)

The owner now approves configurable **sandbox** creator40/platform60, monthly allocation, USD20 minimum or an approved LRD equivalent, USD/LRD, earnings disputes30 days and verified financial users18+. The [derived policy](../PHASE-02_Provisional_Policy.yaml) is the canonical value record. This supersedes historical statements that all those values are unset; it does not approve rounding/tax/FX/reserve/legal treatment or replace independent accounting review. Financial eligibility age is not a determination of every regional advertising consent rule.

**Proposed explicit net-pool definition for accountant/owner review:** For each book/currency/month/source-policy, start with externally verified settled proceeds attributable to completed eligible creator-monetization services. Exclude sales/withholding taxes collected for authorities, provider processing fees attributable to that source, refunds, chargebacks and supported reversals. Separate customer advances/deferred revenue until the recognition condition is met. Do not subtract arbitrary operating costs or move revenue between sources to change the pool. A versioned eligibility policy must enumerate allowed source classes and evidence. Recommend direct creator-monetization sponsorship and verified network remittances only where the commercial agreement permits the share; **ticket face value/organizer liabilities, ticket commission, unrelated Business revenue, deposits and unverified ad impressions/clicks are excluded pending an explicit reviewed source decision**. Google SDK callbacks never become a financial source. Bank/provider statement and contract reconciliation is required for any network revenue input.

Compute creator gross pool = eligible net source amount × approved creator basis points; platform share is the complement. Reserve/hold policy partitions payable versus held amounts transparently and cannot alter the declared share. Creator weights come from the entire finalized eligible monthly Points snapshot, after fraud/artificial self-view/ad exclusions, never individual client counters. Zero total eligible weight leaves the pool unallocated/held with a reviewed disposition; no divide-by-zero or invented beneficiary. Negative net corrections never silently produce a negative payout or unapproved seizure of prior earnings; record a contra-journal and reviewed correction/hold/dispute path linked to original period and policy. Closed statements remain immutable with separately visible corrections.

**Rounding recommendation (pending accountant approval):** calculate exact integer-minor-unit numerators with sufficient precision, allocate floor shares and distribute remaining minor units by largest fractional remainder with stable payee-UUID tie order. The final sum must equal the approved distributable pool per currency/book; persist numerator, denominator, rank and rounding adjustment. Do not use binary floating point or silently round each line independently. Currency exponent and legal rounding mode require reviewed policy; no rate is guessed. Taxes/withholding have separate configured jurisdiction/effective-date/legal-basis and explicit invoice/statement lines; no assumed zero-tax rate when policy is missing.

**FX:** keep USD and LRD balances/journals/pools separate. No automatic conversion of the USD minimum. An approved LRD equivalent or a dated verified FX quote with source, direction, exact decimal rate, validity, fees, approver and customer disclosure is required. Record both original and converted amounts plus rate evidence; balance each currency with explicit FX-clearing entries and preserve any realized difference. Missing/stale rate disables conversion/payout rather than guessing a market rate. Provider currency support/settlement and applicable exchange rules require confirmation.

**Events:** reservation600s, commission500bp of ticket value, settlement7 days after event completion are sandbox inputs, conditional on verified funds/reconciliation/no unresolved disputes. Cancelled events require full ticket-value refund under approved terms. Propose commission reversal on cancelled ticket value so retained platform commission cannot reduce that refund; treatment of taxes/external provider fees and reserve funding requires legal/accounting approval. Reservation expiry and settlement eligibility are different clocks; a late payment cannot automatically re-create inventory. Event cancellation first freezes issuance/settlement and records every refund obligation before asynchronous processing.

**Not yet approved:** the net source allowlist/recognition treatment above, rounding mode, tax policies, reserve amounts, FX source/rate/LRD minimum and exact commercial terms. These are consolidated review questions, not a request to approve the already granted40/60, USD20, currencies, age or schedules again. AC-01..11 remain unsigned independent accounting workpapers.

## Owner technical design principles — DEC-P2-17 (30 November 2026)

The owner kept the approved **40/60 allocation** (creator pool 40%, platform 60%; DEC-P2-05) and did not reopen the earlier proposed 55/45 split. The owner approved these principles as technical design direction:

1. Only recognized, collected and reconciled eligible revenue enters an approved pool, and unverified revenue is never allocated.
2. Ticket face value is not creator-shareable revenue.
3. Points are immutable allocation weights, never cash.
4. Each currency has its own pool.
5. Arithmetic is exact decimal, and amounts are stored in integer minor units.
6. Allocation uses the deterministic largest-remainder method in section 5 step 4, and the money allocated always equals the pool.
7. Journals are append-only, and corrections are made by reversals and correction runs.
8. Idempotency and financial separation of duties are required.
9. No tax, reserve percentage, exchange rate or accounting recognition rule is guessed.
10. Existing approved payout eligibility and thresholds are kept (USD 20, age 18+, verified user).

These principles settle the method, not the accounting policy. `rounding_mode`, `tax_policy`, `fx_source_and_rate` and `reserve_policy` stay `null` and disabled in the [provisional policy](../PHASE-02_Provisional_Policy.yaml). An appropriately qualified independent accounting review (DR-FIN-04, section 12) is still required before Finance implementation. This is owner direction, not an accountant's sign-off.

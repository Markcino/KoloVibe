# Owner-review supplement: outstanding decisions and external gates

**Status: advisory, not a decision, legal advice or professional sign-off.** Evidence snapshot: fetched `origin/main` at `6fa4b696729e9df2c7ca7613fd9ee685fa0fb8ae` and GitHub issues on 5 December 2026. A later decision, issue comment or review may change an item; recheck before acting. Issue links below are existing work, not new assignments.

This supplement links rather than replaces the [mandate](Full_Application_Mandate_2026-11-27.md), [owner decisions](Owner_Decisions_Phase2_2026-11-30.md), [governance gate register](phase1/PHASE-01_Governance_Gate_Register.md), [DOC-209](../architecture/DOC-209_Consolidated_Open_Decisions.csv), [external assurance tracker](phases/PHASE-02_External_Assurance_Tracker.md) or GitHub Issues. For legal sources and their verification limits see the existing [sources register](../legal/sources.md); unverified Liberian sources are questions for qualified counsel, not established law here. No legal or marketing drafts are reproduced.

**Do not ask again:** A–J, GD-01–08, the approved requirement sets, DEC-P2-18 deletion schedule, DEC-P2-20 infrastructure ceiling and conditional preference, DEC-P2-21/22 contract choices, and DEC-P2-25/26 are already recorded. The 40/60 split and other numeric finance and privacy values are **provisional engineering/sandbox direction**, not approved commercial or production terms. Phase 2 remains BLOCKED; dependency-based development under DEC-P2-25 is not phase closure. Production is NO-GO: no live payments or payouts, paid/live ads, production deployment, destructive changes, store submission or publication follows from this paper.

## Decisions and actions

Suggested wording below is a **request**, not evidence of approval. Where evidence is missing, a choice to obtain it does not waive it or authorize spending.

### 1. Operator, jurisdictions and qualified legal review

- **Requirement / blocker:** EA-03/04/05 require qualified legal advice and approved, versioned texts. The [legal index](../legal/README.md) records the operator entity, establishment and countries offered as unknown; the status and applicability of several Liberian sources are unverified. Drafts merged in [#387](https://github.com/Markcino/KoloVibe/pull/387) are not sign-off.
- **Recommend:** Owner identify the actual operating entity and intended markets, then engage appropriately qualified counsel for each relevant jurisdiction to verify applicability, privacy, payments, copyright, consumer and child-safety questions and review the existing drafts. **Alternative:** defer market/entity selection and counsel engagement; keep publication blocked. **Impact:** uncertainty affects contracts, costs, contacts, compliance and store claims; no legal result can be inferred from engagement.
- **Issues:** [#165](https://github.com/Markcino/KoloVibe/issues/165), [#136](https://github.com/Markcino/KoloVibe/issues/136), [#388](https://github.com/Markcino/KoloVibe/issues/388).
- **Can proceed:** versioned consent mechanisms and research preparation; no unapproved text published. **Owner request:** “Identify the operator and intended markets and arrange qualified counsel review; record advice and any subsequent decisions separately.”

### 2. Privacy retention, deletion and residency

- **Requirement / blocker:** Decision C and EA-03 require category-specific retention, exceptions/holds, residency and deletion assurance. [DEC-P2-18](Owner_Decisions_Phase2_2026-11-30.md#dec-p2-18--account-deletion-deadline-schedule-30-november-2026) already selects the provisional schedule; [policy](../architecture/PHASE-02_Provisional_Policy.yaml) says `production_enforcement: false`. Counsel's advice on applicable law, transfer, lawful basis, periods and deadlines and production residency is not recorded. Runtime completion, backup age-out and restore-safe deletion need evidence; [#310](https://github.com/Markcino/KoloVibe/issues/310) tracks the deletion notice.
- **Recommend:** obtain EA-03 advice, then owner decide any remaining category/hold/residency values or necessary changes to provisional values against that advice. **Alternative:** defer production policy and keep unset/destructive processing fail-closed. **Impact:** premature purge risks data loss or legal conflict; over-retention increases privacy and security exposure; staging measurement and production data processing remain gated.
- **Issues:** [#136](https://github.com/Markcino/KoloVibe/issues/136), [#152](https://github.com/Markcino/KoloVibe/issues/152), [#273](https://github.com/Markcino/KoloVibe/issues/273), [#310](https://github.com/Markcino/KoloVibe/issues/310), [#144](https://github.com/Markcino/KoloVibe/issues/144).
- **Can proceed:** non-destructive mechanism development and disposable-data tests under DEC-P2-25. **Owner request:** “Obtain counsel's written advice and return the remaining category, hold and residency choices for my decision; do not enforce production values meanwhile.”

### 3. Accounting and commercial financial policy

- **Requirement / blocker:** EA-01 and [Finance decision record](../architecture/finance/FIN-Owner_Decisions_Required_PHASE9A.md) require a named qualified independent accountant and written review of posting design, AC-01–11, net pool, rounding, tax, FX, reserves, corrections and points rules. Actual independent findings/sign-off are not recorded. Production recognition, eligible sources, pool deductions, LRD payout minimum, fees, holds, clawbacks, eligibility, disputes and other terms remain incomplete; do not reopen already approved sandbox directions.
- **Recommend:** engage the independent accountant and relevant payments/tax counsel, then decide and version only the remaining commercial values in light of their findings. **Alternative:** defer commercial policy; retain `parameter_not_approved` and sandbox-only operation. **Impact:** without review, allocations, statements and payouts risk misstatement, disputes and loss; professional findings are not owner approval and vice versa.
- **Issues:** [#141](https://github.com/Markcino/KoloVibe/issues/141), [#137](https://github.com/Markcino/KoloVibe/issues/137), [#313](https://github.com/Markcino/KoloVibe/issues/313), [#314](https://github.com/Markcino/KoloVibe/issues/314), [#316](https://github.com/Markcino/KoloVibe/issues/316), [#319](https://github.com/Markcino/KoloVibe/issues/319).
- **Can proceed:** approved sandbox ledger and tests; unset allocation and payout values remain disabled. **Owner request:** “Arrange independent accounting and legal review; present unresolved commercial policy fields and findings for my separate decision.”

### 4. Payments and payout providers

- **Requirement / blocker:** FP-PAY and EA-06 require an eligible provider, signed sandbox access and actual webhook/payout documentation. No selection, eligible merchant acceptance, signed sandbox access, complete fee/settlement/refund terms or provider-specific protocol evidence is recorded. Payout capability may require a separate provider. [Assessment](../architecture/finance/FIN-Liberia_Provider_Assessment.md) distinguishes documented leads from unverified capability.
- **Recommend:** obtain non-binding, comparable written capability and cost evidence from Lonestar MTN and Orange Liberia, with Ecobank as a bank alternative; select sandbox provider(s) only after eligibility and security, legal and accounting review. **Alternative:** continue the deterministic simulator, or compare other eligible providers with equivalent evidence. **Impact:** provider delay blocks actual sandbox integration; uncertain fees, coverage, KYC, refunds or settlement can prevent live launch or create losses.
- **Issues:** [#315](https://github.com/Markcino/KoloVibe/issues/315), [#316](https://github.com/Markcino/KoloVibe/issues/316), [#319](https://github.com/Markcino/KoloVibe/issues/319).
- **Can proceed:** provider-independent design and simulator tests; do not invent APIs or credentials. **Owner request:** “Arrange non-binding provider evidence and bring me a documented sandbox selection; no agreement, live connection or transaction is authorized by this request.”

### 5. Advertising and store payment channel

- **Requirement / blocker:** EA-05 requires written Apple and Google responses and counsel's view on staff-mediated advertising invoicing; FP-PAY also calls for written store confirmation on ticket and payout treatment. EA-09 requires AdMob account/app approval and policy confirmation for live ads. These responses and live approvals are not evidenced. The approved channel is a **design**, not store or legal clearance.
- **Recommend:** request written store and counsel assessment of the actual journeys, and complete AdMob eligibility review before the owner decides any live channel. **Alternative:** keep purchases and live advertising disabled while developing test-mode tooling. **Impact:** an unconfirmed channel risks store rejection and financial/compliance exposure; account approval alone cannot authorize paid delivery.
- **Issues:** [#322](https://github.com/Markcino/KoloVibe/issues/322), [#323](https://github.com/Markcino/KoloVibe/issues/323), [#165](https://github.com/Markcino/KoloVibe/issues/165), [#166](https://github.com/Markcino/KoloVibe/issues/166).
- **Can proceed:** staff-mediated tooling and official test units under existing controls. **Owner request:** “Obtain written store and counsel responses and account evidence; return the channel and live activation for separate decisions.”

### 6. Age, audience and child-safety publication

- **Requirement / blocker:** FP-DST DST-D3 and [#388](https://github.com/Markcino/KoloVibe/issues/388) leave minimum account age, accurate age-rating answers, Play category/audience and creator-content age restriction unresolved. #388 identifies a conditional Social-category child-safety page issue against the limited public-web ruling. Applicable store rules and legal obligations require current verification by counsel and the stores; no minimum age is established here.
- **Recommend:** after qualified child-safety/privacy review, owner select the actual audience and minimum age, provide truthful rating answers, and decide a compliant publication location if a child-safety page is required. **Alternatives:** another accurate audience/category or a separately approved narrow public-page extension; neither is a workaround for applicable requirements. **Impact:** wrong declarations or absent age controls can expose children and block store review; expanded public surface adds operational and security responsibility.
- **Issues:** [#388](https://github.com/Markcino/KoloVibe/issues/388), [#166](https://github.com/Markcino/KoloVibe/issues/166), [#165](https://github.com/Markcino/KoloVibe/issues/165).
- **Can proceed:** requirements and test preparation; no claim that the age restriction exists. **Owner request:** “After counsel review, decide the minimum age, intended audience and accurate store answers, and the permitted child-safety page location if required.”

### 7. Infrastructure, funding and custody

- **Requirement / blocker:** DEC-P2-20 sets a production-only USD 1,000/year ceiling, separately funded unchanged staging and conditional OVH Option B preference with OCI paid fallback. It does **not** accept complete design or authorize purchases. EA-08 and [DOC-209 INF-01–14](../architecture/DOC-209_Consolidated_Open_Decisions.csv) require written quotes, Monrovia latency, private transport, capacity, failure-domain and legal evidence; release/assurance funding, DNS/key custody and responders remain open. Known cost sensitivities are not complete budgets; unknown costs are not zero.
- **Recommend:** obtain evidence and complete an itemized exposure including independently funded assurance and operations; then owner choose final region, feasible transport/topology and custodians and explicitly disposition any funding shortfall. **Alternative:** defer production or consider the documented OCI fallback if evidence supports it; do not silently change targets or the existing ceiling. **Impact:** insufficient headroom, unsupported private links, missing backups or unpriced obligations can undermine availability, confidentiality and recovery; delaying leaves production blocked.
- **Issues:** [#139](https://github.com/Markcino/KoloVibe/issues/139), [#274](https://github.com/Markcino/KoloVibe/issues/274), [#144](https://github.com/Markcino/KoloVibe/issues/144), [#145](https://github.com/Markcino/KoloVibe/issues/145), [#147](https://github.com/Markcino/KoloVibe/issues/147).
- **Can proceed:** research, cost modeling and authorized non-destructive measurements. **Owner request:** “Return complete quotes, legal/latency/capacity evidence, funding gaps and named custody/on-call options for my review; no purchase, provisioning or deployment is authorized.”

### 8. Independent security assurance

- **Requirement / blocker:** EA-02 requires qualified independent assessment of DOC-203, DOC-206, DOC-205 and the 49-row STRIDE review, with written findings and no unresolved critical/high design risk. [#161](https://github.com/Markcino/KoloVibe/issues/161) separately requires a penetration test, remediation/retest and signed release assessment; internal owner review and CI do not substitute. Assessor, engagement terms and dated findings are not recorded.
- **Recommend:** owner arrange qualified independent assessment and later authorized penetration test/retest; track findings to closure on the assessed revision. **Alternative:** defer engagement and retain the release blocks; do not accept unresolved critical/high design risks as a substitute. **Impact:** delay blocks assurance and release; engagement and remediation costs are unknown.
- **Issues:** [#140](https://github.com/Markcino/KoloVibe/issues/140), [#159](https://github.com/Markcino/KoloVibe/issues/159), [#161](https://github.com/Markcino/KoloVibe/issues/161).
- **Can proceed:** approved security improvements and local tests; no unapproved live testing. **Owner request:** “Arrange independent design assessment and a separately scoped, authorized penetration test and retest; record findings without treating engagement as a pass.”

### 9. Store readiness and publication authorization

- **Requirement / blocker:** FP-DST and EA-10 require accurate disclosures, signed builds, account and signing custody, review acceptance and explicit owner authorization. Organization accounts and static-site direction are already approved; actual account/entity, contacts, signing ownership, completed disclosures, release evidence and store outcomes are not evidenced here. Submission/publication is separately gated; store review is not the owner's release decision.
- **Recommend:** identify actual authorized account/key custodians and contacts; prepare evidence against [FP-DST](../requirements/FP-DST_Store_Distribution_Requirements_PROPOSED.md), then request explicit authorization only when legal, security, payment and release criteria are met. **Alternative:** defer submission; do not substitute unreviewed claims or a personal-account choice for the approved organizational direction. **Impact:** missing custody can prevent builds/recovery; inaccurate disclosures and premature submission risk rejection and exposure.
- **Issues:** [#166](https://github.com/Markcino/KoloVibe/issues/166), [#164](https://github.com/Markcino/KoloVibe/issues/164), [#168](https://github.com/Markcino/KoloVibe/issues/168), [#165](https://github.com/Markcino/KoloVibe/issues/165).
- **Can proceed:** release-package and checklist preparation subject to existing gates. **Owner request:** “Identify actual organizational account, signing and support custodians; return the evidenced release package for a separate submission and publication decision.”

### 10. Owner review and research evidence

- **Requirement / blocker:** P2-E14 requires review of feature-specific criteria and actual Stage 1 role signatures; E18 follows E14. EA-07 requires real stakeholder findings or a separately written owner research waiver. The [E14 pack](phases/PHASE-02_Owner_Review_Session_E14.md) and [E18 pack](phases/PHASE-02_Owner_Review_Session_E18.md) identify reviewed hashes; the current traceability matrix may have changed, so refresh hashes before review rather than treating historic pack hashes as current. A research waiver, if chosen, is not fabricated research.
- **Recommend:** review the current exact revision and record findings and role-specific signatures; conduct real stakeholder sessions, or explicitly document a justified waiver under EA-07. **Alternative:** defer review/research and leave criteria BLOCKED. **Impact:** phase closure is delayed; a waiver does not establish stakeholder evidence or waive external professional assurance.
- **Issues:** [#133](https://github.com/Markcino/KoloVibe/issues/133), [#134](https://github.com/Markcino/KoloVibe/issues/134), [#301](https://github.com/Markcino/KoloVibe/issues/301).
- **Can proceed:** dependency-satisfied development. **Owner request:** “Review the refreshed E14/E18 evidence by role and record findings; conduct stakeholder research or record my separate reasoned E13 waiver.”

### 11. Engineering values surfaced by current draft work

These are owner-reserved engineering values that draft PRs leave unset and fail-closed. They are not external gates, but engineering cannot supply them, under the rule against invented policy or infrastructure values. Each draft PR is unmerged and unaccepted.

- **Shared image pipeline ([#384](https://github.com/Markcino/KoloVibe/issues/384), draft [#394](https://github.com/Markcino/KoloVibe/pull/394)):**
  - **Idempotency expiry.** The per-capability idempotency expiry for image intents. DEC-P2-21's 24-hour non-financial minimum is a floor, not this capability's value.
  - **`avatar_profile` authority.** The owning domain that authorizes it. The authority map is empty, so no purpose can open.
  - **Malware scanner.** The approved scanner. `content_structural_v1` is a structural check, not antivirus.
  - **Resource limits.** Measured limits to replace the provisional policy's unmeasured null keys.
  - **Current behavior.** Until these are decided, intent, complete and delete answer `policy_unavailable`.
- **Finance-to-Events transport ([#383](https://github.com/Markcino/KoloVibe/issues/383), draft [#395](https://github.com/Markcino/KoloVibe/pull/395)):**
  - **Broker plan.** The exchange, queues, dead-letter topology and per-service grants for staging and production.
  - **Timeouts.** The `KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS`, `KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS` and `KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS` values. The 10-second values exist only in disposable test harnesses.
  - **Key custody.** Custody and rotation of the Finance event-signing key and the Events trust file.
  - **Dead-letter isolation.** Whether a producer may reach a consumer's dead-letter queue.
    - The shared delivery policy stores dead letters through the consumer's own exchange. In the disposable harness, `kolovibe.events.deadletter` is bound to `kolovibe.events`, which Finance may write to. Finance could therefore forge dead-letter records or fill the bounded queue.
    - Other producer and consumer pairs follow the same pattern.
    - One option is a dead-letter exchange that producers cannot write to. That changes the shared topology, so it belongs in this plan (review finding L1 on #395).
  - **Current behavior.** Both broker apps refuse to start outside `KOLOVIBE_ENV=local`, or without explicit timeouts, until this plan is approved. The Events worker also refuses to start without a usable trusted Finance key.
- **Required CI checks:** whether to add the disposable RabbitMQ broker job (`Disposable RabbitMQ broker verification`) to branch protection's required checks once it passes on main. Changing branch protection is an owner action. The job is runner-local evidence, not deployed-broker evidence.
- **Recommend:** decide each value against measured staging evidence and the threat model, and record it in the canonical decision record. **Alternative:** leave it unset, so the capability stays closed. **Impact:** unset values keep image uploads and the Finance-to-Events path disabled outside local development. Values chosen without measurement risk resource exhaustion, unbounded retries or replay windows that are too short.
- **Can proceed:** fail-closed implementation, disposable-broker CI and local tests. **Owner request:** “Return measured proposals for the image expiry, limits, scanner and `avatar_profile` authority, and a broker plan with timeouts, key custody and dead-letter isolation, for my decision. Do not set production values meanwhile.”

## Recording and gate discipline

Record an actual owner decision in the canonical decision record with exact scope, evidence, date and conditions; update existing issues and re-evaluate the relevant criteria only from evidence. External reviews must identify the qualified party, revision and dated findings in the [assurance tracker](phases/PHASE-02_External_Assurance_Tracker.md). A recommendation, engagement, draft, merge, CI result or this supplement is not professional sign-off, risk acceptance, spending approval, deployment, store submission or a go-live decision.

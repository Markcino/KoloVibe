# Owner architecture review session: P2-E04 (Notifications)

> **Decided 2 December 2026 (DEC-P2-26, 05:48 UTC).** The owner confirmed P2-E04 **PASS at the architecture-design level** on merge commit `eea6bde` ([record](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-26--owner-confirmation-of-p2-e02-p2-e04-p2-e17-and-p2-e21)). The text below is the preparation record and is kept unchanged.

> **Corrected revision for your formal review (DEC-P2-24, 30 November 2026).** On 30 November at 13:30 UTC you accepted the recommended directions for this criterion, with the requirement to apply and verify the corrections before any verdict changes. They are recorded as [DEC-P2-24](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-24--owner-review-directions-for-e02-e04-e21-e17-e18-and-e14) and applied to the sources in section 6, whose hashes now identify the corrected files. The dispatcher isolation of E04-2 is unchanged. Section 5 stays empty: DEC-P2-24 is your direction, not your review verdict, and this criterion stays **BLOCKED** until you formally review the corrected revision. The [corrected acceptance package](PHASE-02_DEC-P2-24_Corrected_Acceptance_Package.md) lists every change.

**Prepared 30 November 2026 for Mark Allen Gbalazeh**, acting as architecture reviewer under DEC-P2-01. This is a **preparation pack**, not a review. It holds no signature or finding of yours and changes no verdict. P2-E04 stays **BLOCKED**, and the gate count does not change, until you review the exact revision below and record your decision. Phase 3, staging and production are unchanged.

## Revision under review

The revision is the merge commit of the pull request that adds this pack. Its SHA exists only after merge, so name it in your decision. The file hashes in section 6 identify the content whatever the commit.

**What P2-E04 requires** (approved amendment, DEC-P2-15-A): the Identity ADR, the 19 recipient rules and the source context APIs, the preference and mandatory-safety matrix, and the retry, dedupe and token-lifecycle design. Pass condition: the dispatcher has minimum grants and no credential access, push text is generic, and token transfer, revocation and consent failures are tested before any delivery. Runtime proof is due in Phase 3 (#309) and Phase 8/10 device tests (#158).

**How to use this pack.** For each item in section 1, record ACCEPT, ACCEPT WITH CONDITION or REJECT. Then decide the open choices in section 3. Items marked **Later runtime** are already placed at later gates by DEC-P2-15-A. Approved decisions (GD-03, GD-06, FP-NT, DEC-P2-09, DEC-P2-21, DEC-P2-22) are not asked again.

## 1. Decisions you assess

**Scope as measured on this revision:** 15 Notifications operations in DOC-205, all `planned` (12 for signed-in people, 3 administrator console operations with MFA); 9 internal `notification-context` reads, one per source service, service-only; 19 recipient rules in the catalogue `notification_resolution` block.

| ID | Decision | What the design says | Where | Recommendation | Design or runtime |
| --- | --- | --- | --- | --- | --- |
| E04-1 | Ownership | Identity owns the inbox, preferences, device registrations, purpose consent, versioned templates and delivery attempts. No separate Notifications service; the existing preferences and mail sender are extended | [ADR-NT-001](../../adr/ADR-NT-001_Identity_Notifications.md); [FP-NT](../../requirements/FP-NT_Notifications_Requirements_PROPOSED.md) section 2 | ACCEPT | Design now |
| E04-2 | Dispatcher isolation | `notify-dispatch` runs as `identity_notify_rt` with the notification and consent tables and a restricted contact view (id, current email, locale, active status). It cannot read password, session, MFA or step-up tables. Broker account `identity_notify` consumes only `kolovibe.identity.notify` and cannot read the Identity privacy queue. Provider secrets are scoped to the dispatcher | ADR-NT-001; FP-NT section 6 | ACCEPT | Later runtime: role and ACL tests (#309, Phase 9 #146) |
| E04-3 | Recipient resolution | Producers publish ids-only facts. Identity calls the owning service's signed `notification-context` read, which checks current visibility; the event's account ids are hints, never authority. Resolution runs at enqueue and again at delivery, and a stale or unavailable dependency delays or suppresses, never broadens. No arbitrary callback URLs | Catalogue `notification_resolution.authority`, `.protocol`; 9 `/internal/<service>/notification-context/{resource_id}` reads | ACCEPT | Design now |
| E04-4 | The 19 rules | Finance 5, Events 2, Advertising 1, Engagement 3, Moderation 1, Content 1, Creators 1, Business 3, Identity 2. Each names an owner operation, recipients, category and template. Examples: refunds go to the original payer, not organizer staff; moderation outcomes never reveal the reporter; Business inquiries never put inquiry text in push | Catalogue `notification_resolution.events` | ACCEPT | Design now. Later runtime: per-rule recipient tests |
| E04-5 | Mandatory channels | `P2Preferences` forces the inbox on for `security` and `account_safety`, and email on for `security`. Other categories are the person's choice; marketing needs consent and is disabled for the first release (ADR-NT-001) | DOC-205 `P2Preferences`; FP-NT section 4 | ACCEPT | Design now |
| E04-6 | Push content and deep links | Generic localized text plus an opaque notification id: no names, private text, amounts, evidence, QR data or one-time links. Opening it re-authenticates and rechecks the target; a removed target shows a safe "unavailable" screen | Catalogue `notification_resolution.push`, `.target_contract`; NT-R-006, NT-R-009 | ACCEPT | Later runtime: device tests (#158) |
| E04-7 | Dedupe and delivery | One record per (producer, event id, account, template, channel). Delivery uses a bounded lease. Provider delivery is at least once, so stable delivery ids, collapse keys and client dedupe limit duplicate pushes; exactly-once delivery is not claimed. Receipts are internal telemetry and never create a notification | Catalogue `notification_resolution.dedupe`, `.delivery_receipts`; ADR-NT-001 | ACCEPT | Design now |
| E04-8 | Token lifecycle | A token binds to the current live session. Re-registering an existing token on another account invalidates the earlier binding atomically. Tokens are removed on logout, session revoke, erasure or a provider invalid-token reply, and never logged in full | DOC-205 `P2Device` `x-privacy`; NT-R-005 | ACCEPT | Later runtime: transfer and revocation tests before delivery |
| E04-9 | Provider outage | The inbox is written even when push fails; push retries with backoff; an expired APNs key fails closed and alerts | FP-NT section 11; NT-R-012 | ACCEPT WITH CONDITION: provider retry bound set under DEC-P2-24 (O-E04-3 a), catalogue `notification_resolution.provider_retry`; tests NOT RUN | Later runtime: outage tests |
| E04-10 | Consent | Consent is separate from legal acceptance and from preferences. Records are append-only by purpose and version, with a wording digest; current state is derived. Advertising gets only a minimal signed assertion per purpose. OS permission results never override server age or consent restrictions | ADR-NT-001; `/me/consents` | ACCEPT WITH CONDITION: F-E04-1 (section 2) | Design now |
| E04-11 | Console | Administrator with MFA sees counts, template status and channel metrics only. There is no privileged inbox read. Template and channel changes are audited | `/admin/notifications/*` | ACCEPT WITH CONDITION: F-E04-2 (section 2) | Design now |
| E04-12 | Privacy | Erasure removes inbox rows, tokens and preferences; export includes the inbox and preferences. The deletion-complete notice cannot depend on an inbox deleted by the same request | NT-R-015; ADR-NT-001; catalogue `identity.privacy.state_changed` rule | ACCEPT | Later runtime: privacy fan-out tests |

## 2. Findings from preparation

| ID | Severity | Finding | Status |
| --- | --- | --- | --- |
| F-E04-1 | Medium | `PUT /me/consents/{purpose}` takes the purpose as a free string (path up to 200 characters, body pattern) and again in the body, with no rule that they match. The response allows only `personalized_ads`, `marketing_push` and `marketing_email`. The request also carries a client-supplied `evidence_ref`, although ADR-NT-001 makes evidence a server record with a wording digest. `P2ConsentState`, which has the digest, is defined but used nowhere. The built `PUT /me/marketing-consent` is a second marketing-consent path | **Applied under DEC-P2-24 (O-E04-1 a).** The path takes the `P2ConsentPurpose` enum; the body holds only `version` and `granted`, so path and body cannot conflict; `P2ConsentState` is the one server-owned append-only record with server-generated evidence id and wording digest; the built marketing-consent path keeps its wire contract and writes through to the same authority once built (`x-governance.consent-authority`) |
| F-E04-2 | Low | The template and channel mutations use the generic reviewer object rule ("scoped active grant … claim and version required on case decision"), but they have no grant and no case. They also have no step-up, although a template change alters wording that every recipient sees | **Applied under DEC-P2-24 (O-E04-2 a).** Template and channel changes use a configuration object rule with a version precondition and audit; every template change, including publication, needs step-up, and so does enabling a channel; disabling a channel stays immediate without step-up but authenticated, MFA-checked, authorized and audited |

## 3. Open design choices (your decision is needed)

| ID | Choice | Options | Recommendation |
| --- | --- | --- | --- |
| O-E04-1 | Consent contract (F-E04-1) | (a) Purpose becomes the same enum in path and body (or body only); `version` must equal the currently published wording; the server records the wording digest and evidence, and the client no longer sends `evidence_ref`; `P2ConsentState` becomes the stored record or is removed; the built marketing-consent path is kept for compatibility and writes through to the same record; (b) keep as is and enforce in code | **(a).** It removes a client-controlled evidence field and gives consent one authority |
| O-E04-2 | Console configuration (F-E04-2) | (a) A configuration object rule with a version precondition; step-up to publish a template or enable a channel; disabling a channel (the kill switch) stays immediate without step-up; (b) step-up for every change; (c) keep as is | **(a).** It protects wording seen by everyone but keeps the emergency stop fast |
| O-E04-3 | Provider retry bound (E04-9) | (a) Apply the DEC-P2-21 bounds to provider calls too: 10 attempts including the first, 2 s base, 900 s cap, full jitter; then mark the channel attempt failed while the inbox item stays; (b) set separate provider bounds after Phase 3 measurement | **(a)** as the starting value, re-measured in Phase 3, so there is one documented retry rule |

**Values that stay configurable and are not E04 design decisions:** inbox visibility days, quiet hours, per-category push rate, template locales (FP-NT `[OWNER VALUE]`, NT-D3), Firebase project ownership (NT-D1, recommended an organization-owned project) and per-category lawful basis and retention (ADR-020, #136).

## 4. Review checklist

- [ ] E04-1 to E04-12 dispositions recorded
- [ ] O-E04-1 to O-E04-3 decided
- [ ] Later-runtime obligations correctly placed (DEC-P2-15-A)

## 5. Your decision record (empty until you supply it)

| Field | E04 |
| --- | --- |
| Reviewer and role | |
| Exact commit and file hashes reviewed | |
| Review date (UTC) | |
| Verdict (PASS / FAIL / BLOCKED) | |
| Items accepted, conditioned or rejected | |
| Open choices O-E04-1 to O-E04-3 | |
| Findings and severity | |
| Conditions and due gate | |
| Signature or decision reference | |

Once you send your decision in words, it will be recorded as a DEC-P2 entry and any accepted choice will be applied. The verdict will only be re-evaluated after that.

## 6. Files and hashes for this revision

| Item | Path | SHA-256 |
| --- | --- | --- |
| Identity notifications ADR | `docs/adr/ADR-NT-001_Identity_Notifications.md` | `465fe6619813e3b8eb6c8b0ece9107b416e233c4f20a221978be878ea3c5419b` |
| Notification requirements | `docs/requirements/FP-NT_Notifications_Requirements_PROPOSED.md` | `08386babdc6c1905e2fdecc259b3ee43b865587e4d6604a87dcb6f1182de5199` |
| Canonical OpenAPI, version 1.4.0-review | `docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml` | `eb6466214dddd8c10127707b8f2db9b8709a15fe7976ea5a6a6cf9530e91ab3d` |
| Canonical event catalogue, version 1.4.0-review | `packages/contracts/events/catalogue.yaml` | `6fcc7c84d66c5f70e19c45582f48465eb52cd5ac4e5c21e7bc171c47ac15e28d` |
| Provisional policy | `docs/architecture/PHASE-02_Provisional_Policy.yaml` | `73a4d85f8aee3e4a0926ccf8d891b3bcdd663d9e44674c381b5bc6816a65bed9` |

If any of these files changes before you record your decision, the hashes no longer match and this pack must be refreshed.

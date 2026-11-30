# DOC-003 — Restricted-pilot stakeholder research

**Status: In review — method approved by the owner on 2026-11-22.** [Owner decision](https://github.com/Markcino/KoloVibe/issues/133#issuecomment-7076320307). Research execution/section acceptance is not implied. This is a protocol and empty evidence template, not completed research. Accountable owner: Mark Allen Gbalazeh (@Markcino). Related to #133; decision brief: [S1-133-RESEARCH](S1-133_Document_Control_Decision_Brief.md#s1-133-research--record-research-or-waive-it).

## Recommended protocol

Conduct a short walkthrough for each R1 role: viewer, creator, assigned moderator and supervising administrator. One participant may cover multiple roles; report the actual coverage and limitations. Use synthetic accounts/content and sanitized summaries. No paid vendor, recordings, identification documents, dates of birth, passwords, tokens, private moderation evidence or participant contact lists in Git. Obtain voluntary participation consent; use adult participants for this restricted-pilot research. Any minors/general-release research needs separate review, not an invented age-verification policy.

| Role | Walkthrough | Measurable result to record |
| --- | --- | --- |
| Viewer | Sign in, find/play approved content, like/report, identify privacy controls | Which task steps completed without prompting; errors and misunderstandings |
| Creator | Understand eligibility, upload rights attestation, private review, points and appeal | Correctly explains content permission responsibility and that points are non-cash; observed task gaps |
| Moderator | Review assigned item and recorded reason; explain denied unassigned access | Correctly identifies assigned scope and independent appeal reviewer requirement |
| Administrator | Supervise within authorized scope; explain MFA and audit access | Correctly distinguishes supervision from unrestricted role/points/payout authority |

Before each walkthrough, define success for the chosen tasks. Record outcomes honestly, including failures; do not mark acceptance solely because this protocol exists. Link findings to PRD sections, SRS IDs, an issue, an owner and the decision needed. Do not include deferred business, ticketing, live-streaming or cash-payout workflows.

## Sanitized evidence template — no sessions recorded

| Session ID | Actual session date | Role coverage | Participation consent recorded privately | Tasks/outcomes | Requirement links | Finding/issue and owner |
| --- | --- | --- | --- | --- | --- | --- |

Keep only the minimum sanitized findings in the repository. Avoid recordings/raw personal notes. Any necessary identifiable material requires an approved private handling/deletion decision under #136; this protocol does not choose the platform retention schedule or a new processor.

## Completion record

Research state: **Pending — no findings recorded**.

Completion requires actual role coverage, dated sanitized findings, limitations, linked follow-ups and owner acceptance of the research or documented residual risk. It does not prove representative market demand, application security or production readiness.

- Protocol owner decision: Approved by Mark Allen Gbalazeh — method only
- Decision reference: https://github.com/Markcino/KoloVibe/issues/133#issuecomment-7076320307
- Actual decision date: 2026-11-22

## Alternative formal waiver — empty, not recommended

- Owner waiver decision: Pending
- Rationale and unavailable evidence:
- Affected PRD/SRS requirements:
- Compensating checks and pilot feedback checkpoint:
- Expiry or next review gate (owner to choose):
- Accepted residual risk and accountable owner:
- Decision reference and actual decision date:

Do not infer a waiver from schedule pressure, a merged draft, or CI success.

## Full-application protocol addendum (Phase 2, 27 November 2026)

The mandate supersedes the earlier R1-only exclusions above. In addition to the four original roles, cover Business customer/owner/staff (verification and contact privacy), organizer/check-in staff/attendee (inventory expiry, refund and revoked QR), advertiser (review, consent, unavailable mobile funding), Finance maker/approver/releaser/payee (SoD and non-cash points), notification recipient (denied permission and confidential lock-screen content). Use sandbox/synthetic data only. Record actual participants' role coverage and limitations privately; publish sanitized outcomes and linked issues only. **No sessions have been conducted by this Phase 2 repository task. No research waiver or result is implied.** The owner-approved lean method stays in force; appoint participants and accept findings on #133.

## Executable role walkthrough cards — prepared 28 November

Use these cards with the canonical Figma definitions/prototype; identify prototype limitations before starting. A prototype cannot prove server authorization, settlement or accessibility on a device. Coordinator: Mark Allen Gbalazeh. Participant scheduling, consent and actual results remain **NOT RUN**. Read aloud: “These screens are proposals. Use the synthetic account only. You may stop at any time; we are testing the design. No real payment or personal evidence is needed.” Ask the participant to explain each outcome before prompting; record prompt count and the first point of confusion, rather than assigning a fabricated success score.

| Card / coverage | Task and design checkpoints | Success observation to record | Error/recovery and debrief | Requirement / issue |
| --- | --- | --- | --- | --- |
| R01 Viewer / recipient | Sign in, find an approved video, play, like, open comments, report abuse; locate deletion and notification preferences | Can find controls and distinguish public identity from private account information; points are not payment | Lost network while posting: recover draft without duplicate; denied push: inbox remains available; ask what another viewer sees | FR-001/002/007/008/013/017; CM-R-001/013; NT-R-005; #133/#134 |
| R02 Creator | Apply, attest rights, upload, inspect processing/rejection, edit own metadata, inspect eligible/pending/reversed points | Explains evidence responsibility, publishing review and non-cash recognition | Interrupted upload, restricted creator, private video preview; independent appeal route; ask when public viewers can see the video | FR-004..012/014; #133/#310 |
| R03 Business customer | Search/filter, open listing/hours, inspect contact disclosure, send inquiry, confirm interaction, write/edit/withdraw review | Identifies which contact data is public; review eligibility and who sees inquiry text | Closed business, revoked invitation, offline message and duplicate review; report without publishing private evidence | FP-BZ-01..06; #133/#134 |
| R04 Business owner/staff | Register with grant, submit evidence, edit profile, publish approved revision; invite staff; staff replies in inbox | Owner can distinguish private verification from public profile and staff scope | Staff attempts owner-only action, access removed mid-session, leave last-owner protection; ask who can change contacts | BIZ requirements; Decision G; #133/#134 |
| R05 Attendee | Discover event, reserve quantity, review authoritative total, create order, follow sandbox handoff, open ticket | Explains reservation expiry and that redirect/animation is not proof of payment | Payment unknown/late after expiry, sold out, cancelled event, partial refund request and pending refund; never show valid QR before authoritative issuance | PAY-R-001..013; EV-R-001..096; #133/#315/#319 |
| R06 Organizer/check-in | Verify organizer, create revision and ticket type, assign check-in staff, scan synthetic credential, view counters | Can distinguish organizer management from assigned check-in role and buyer privacy | Wrong event, already admitted, revoked/refunded credential and offline denial; ask whether a second scan admits another attendee | Events E1..E7; #133/#319 |
| R07 Advertiser | Verify, link owned Business, draft schedule/creative, submit, inspect reason and appeal; view invoice | Identifies reviewed version and sponsored disclosure; sees that mobile purchasing is unavailable | Rejected creative, suspended campaign, exhausted budget, missing consent; no external purchase button or instruction | AD-R-001..075; PAY-D2; #133/#322 |
| R08 Payee | Inspect allocation, statement, snapshot explanation, eligibility, tokenized destination and sandbox payout request | Explains difference among allocation, held, payable, submitted and settled; no Points redemption | Missing identity policy/provider, changed destination, unknown payout outcome, dispute and cancellation; ask what creates a cash obligation | Decision J; FN-R-001..084; PAY-R-014..020; #133/#141 |
| R09 Finance maker/checkers/releaser | Separate synthetic actors prepare revenue/policy, reconcile discrepancy, approve twice, release batch; auditor reads | Correctly assigns each actor and identifies why the maker cannot approve or release own work | Same person second approval, payee conflict, grant revoke, freeze, duplicate provider reference, closed period correction | FIN controls / DR-FIN-04; #133/#140/#141 |
| R10 Moderator | Claim assigned report, inspect redacted context, decide with code, review appeal as a different reviewer | Understands assignment scope, immutable decisions, reporter privacy and independent appeal | Unassigned case, self-affiliation, stale version, deleted/held comment; report source unavailable must not reveal text | FR-013/014; CM-R-017..020; #133/#140 |
| R11 Administrator | Authenticate with MFA, inspect role-specific queue, grant change proposal, delivery metrics and emergency switch | Distinguishes administration from unrestricted Finance/Points authority and sees attributable audit | Expired MFA/proof, wrong-resource proof, permission revoked; no public console/ordinary-user portal | FR-018/021..030; DOC-004; #133/#134 |
| R12 Privacy / ad choice | Inspect generic lock-screen notice; reauthorize deep link; withdraw consent; review quiet hours and deletion request | Understands channel masters versus category controls, marketing off and no ads for minor/unknown age | Stale consent/UMP unavailable, invalid device rebind, removed target; account deletion does not resurrect data via notice | NT-R-001..016; GA-R-001..018; FR-017; #133/#136 |

For each actual run record: card, candidate revision/Figma node, role(s), actual date, consent recorded privately, task result per checkpoint (unprompted / prompted / failed / not attempted), error recovery, participant explanation, observed barrier, requirement/issue, severity, accountable follow-up and accepted limitation. Include keyboard/screen-reader/large-text coverage only if it was actually exercised. Do not substitute an agent walkthrough for a participant session. Owner reviews sanitized findings and each of the 27 [section decisions](detail_baseline_review.csv); the signature/date cells remain empty until a real response.

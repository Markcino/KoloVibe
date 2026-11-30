> Source: platform_PRD_v0_2_scope_approved.docx (text export; original formatting, formulas and embedded images are not included). Original review status is retained.

> **Current authority — 30 November 2026:** [DEC-P2-01..15](../governance/Owner_Decisions_Phase2_2026-11-30.md) approves scoped engineering decisions and provisional sandbox defaults; [derived policy](../architecture/PHASE-02_Provisional_Policy.yaml) is canonical for those values. Older statements that every value/provider direction is unset are historical where superseded. No blanket detailed-section approval, completed research, legal/accounting assurance, live activation or Phase 3 authorization is inferred.

> **Full-product reconciliation — 30 November 2026 (DEC-P2-17):** the owner accepted the recommended direction of all 27 section workpapers. Each section below now opens with its amendment; the original export text under it is history where it conflicts. Sections with an open external dependency say so. No section is signed.

> Document control (DOC-001): **Detail status: Draft — owner decision pending (#133).** The v0.2 filename retains a v0.1 export body; version resolution and section decisions are in [the review manifest](detail_baseline_review.csv). [DEC-001 approval interpretation](platform_documentation_register_and_DEC001.md#approval-interpretation) applies. No signature or approval date is added.

<PARSED TEXT FOR PAGE: 1 / 5>
PRODUCT REQUIREMENTS DOCUMENT
Liberian-owned content, verified services, events and advertising-funded rewards platform

Version 0.1 — Working draft | 28 October 2026 | Approval status: Pending



1. Product vision and business model

> **Full-product amendment, section 1 (owner direction DEC-P2-17, 30 November 2026).** Use Finance-collected/reconciled shareable revenue and an approved allocation policy; Points only supply immutable non-cash weights. This replaces the conflicting text below, which is kept as history (finding: revenue share is described as a participant entitlement without separating Points from payable money). Owner direction only: it is not a technical, security, legal or independent review signature.

Build a free-to-use platform that helps Liberian creators distribute original entertainment, helps
customers find trustworthy businesses and events, and gives eligible participants a transparent
share of collected company revenue. The company earns revenue from AdMob/AdSense and direct
advertising or sponsorships. The platform does not pay viewers to click or watch Google
advertisements.



2. Problem and opportunity

> **Full-product amendment, section 2 (owner direction DEC-P2-17, 30 November 2026).** Use DOC-003 task completion and failure observations for discovery, publishing, business trust, ticket entry and advertiser review. This replaces the conflicting text below, which is kept as history (finding: opportunity statements lack measurable user acceptance and do not cover all approved roles). Owner direction only: it is not a technical, security, legal or independent review signature. **Open external dependency:** Actual DOC-003 role sessions (NOT RUN; no waiver); presented separately in the [decision record](../governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-17--owner-direction-on-the-phase-2-review-30-november-2026).

   Original creators need distribution, discoverability and transparent engagement reporting.
   Customers need reliable business information and authentic service feedback.
   Organizers need trustworthy ticket purchase and entry verification.
   The company must control video delivery costs, fraud, moderation and advertising-policy risk.



3. Product goals and success measures

> **Full-product amendment, section 3 (owner direction DEC-P2-17, 30 November 2026).** Retain measured baselines; require full Must journey acceptance, reconciled Finance results and approved SLO/cost targets before production. This replaces the conflicting text below, which is kept as history (finding: pilot-only financial readiness and unspecified baselines conflict with complete-product delivery). Owner direction only: it is not a technical, security, legal or independent review signature. **Open external dependency:** Production SLO and cost targets depend on the production infrastructure design (owner section 7, incomplete message); presented separately in the [decision record](../governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-17--owner-direction-on-the-phase-2-review-30-november-2026).

Goal                              Proposed measure                  Baseline / target

Creator activation                Verified creators publishing an   Baseline to be measured in
                                  original item                     pilot
Viewer experience                 Successful playback / failed      Baseline and SLO to be
                                  playback                          approved
Integrity                         Qualified vs rejected             Measure by fraud category
                                  engagement events
Moderation                        Time from report to               Policy and target pending
                                  disposition
Financial readiness               Reconciled revenue and ledger     No payouts in initial pilot
                                  discrepancy rate
Cost discipline                   Cost per active viewer and        Measure real pilot usage
                                  delivered minute




4. Stakeholders and user roles

> **Full-product amendment, section 4 (owner direction DEC-P2-17, 30 November 2026).** Use viewer/creator plus scoped organization memberships and privileged Finance grants; Flutter for ordinary roles, MFA console for staff reviewers. This replaces the conflicting text below, which is kept as history (finding: role list omits staff/check-in/analyst/payee and could imply standalone finance application roles). Owner direction only: it is not a technical, security, legal or independent review signature.

Role                                               Core needs

Viewer                                             Register, browse, play, like, report, manage
                                                   privacy
Creator                                            Verify profile, upload original media, view
                                                   eligible points, appeal moderation
Business owner                                     Claim/verify listing and respond to genuine
<PARSED TEXT FOR PAGE: 2 / 5>
                                                  reviews (later)
Event organizer                                   Create events, track paid tickets, validate
                                                  entries (later)
Moderator                                         Review reports, remove or restore content with
                                                  reasons
Finance officer                                   Reconcile receipts, approve settlement and
                                                  payouts (later)
Administrator                                     Manage platform configuration under least
                                                  privilege
Advertiser                                        Buy approved direct placements (later)




5. Release strategy

> **Full-product amendment, section 5 (owner direction DEC-P2-17, 30 November 2026).** Use the eleven mandated phases; keep live activation gates separate from complete engineering scope. This replaces the conflicting text below, which is kept as history (finding: r1..R4 exclusions are historical and cannot defer approved full-product functionality). Owner direction only: it is not a technical, security, legal or independent review signature.

Release                          Included                           Excluded or gated

R1 limited creator pilot         Accounts, profiles, media,         Cash payouts, live streaming,
                                 playback, likes, qualified         paid tickets
                                 engagement, non-cash points,
                                 moderation, admin, test ads
R2 verified businesses           Business ownership                 Automatic cash settlement
                                 verification, services,            unless separately approved
                                 customer evidence and
                                 feedback
R3 events and tickets            Organizer verification,            Payout automation until
                                 payments, refunds, QR ticket       control validation
                                 issuance/redemption
R4 revenue share and             Reconciled eligible revenue,       No guarantee of fixed dollars
payouts                          reward pool, approvals,            per view
                                 provider payouts




6. Pilot user journeys

> **Full-product amendment, section 6 (owner direction DEC-P2-17, 30 November 2026).** Adopt R01..R12 DOC-003 journeys with success, error, permission and recovery checkpoints. This replaces the conflicting text below, which is kept as history (finding: four pilot journeys omit approved Business, Events, Finance, Advertising, Comments and Notifications). Owner direction only: it is not a technical, security, legal or independent review signature.

Viewer
Register → verify contact → browse approved content → play video → like/report → manage sessions.

Creator
Register → apply for creator status → submit identity/rights evidence as applicable → upload →
moderation → publish → see eligible points and holds.

Moderator
Receive flagged content → inspect evidence → decide with reason → notify creator → preserve appeal
record.

Administrator
Authenticate with MFA → perform permitted change → generate audit event → review suspicious
activity.
<PARSED TEXT FOR PAGE: 3 / 5>
7. Core functional requirements

> **Full-product amendment, section 7 (owner direction DEC-P2-17, 30 November 2026).** Trace PRD-F01..14 to FP-000 and approved NT/PAY/GA/DST/CM sets; preserve historical priorities as history. This replaces the conflicting text below, which is kept as history (finding: pRD-F11 Should and later-release labels obscure approved full-product Must requirements). Owner direction only: it is not a technical, security, legal or independent review signature.

ID                                Capability                       Priority

PRD-F01                           Accounts and secure sign-in      Must
PRD-F02                           Role and permission              Must
                                  management
PRD-F03                           Creator profile and              Must
                                  verification status
PRD-F04                           Original media upload and        Must
                                  playback
PRD-F05                           Like, view and engagement        Must
                                  event collection
PRD-F06                           Server-side qualified-           Must
                                  engagement evaluation
PRD-F07                           Auditable non-cash points        Must
                                  balance and adjustments
PRD-F08                           Report, moderation and           Must
                                  appeal workflow
PRD-F09                           Privacy controls, consent and    Must
                                  account deletion workflow
PRD-F10                           Admin review, audit trail and    Must
                                  fraud holds
PRD-F11                           AdMob/AdSense test               Should; conditional approval
                                  integration, independent ad
                                  accounting
PRD-F12                           Verified business services and   R2
                                  reviews
PRD-F13                           Ticket payments, refunds and     R3
                                  QR redemption
PRD-F14                           Revenue pool settlement and      R4
                                  verified payouts




8. Reward and advertising rules

> **Full-product amendment, section 8 (owner direction DEC-P2-17, 30 November 2026).** Points remain non-cash permanently; Finance creates separate obligations from eligible revenue under approved policy and finalized snapshot. Allocation follows the approved 40/60 split (creator pool 40%, platform 60%, DEC-P2-05) and the DEC-P2-17 principles: only recognized, collected and reconciled eligible revenue enters a pool; ticket face value is not creator-shareable revenue; Points are immutable allocation weights; separate currency pools; exact decimal arithmetic in integer minor units; deterministic largest-remainder allocation with monetary conservation; append-only journals, reversals and correction runs; idempotency and financial separation of duties; no guessed tax, reserve, exchange rate or recognition rule. This replaces the conflicting text below, which is kept as history (finding: points wording suggests conversion; no general-release formula or expiry/dispute decisions). Owner direction only: it is not a technical, security, legal or independent review signature. **Open external dependency:** Independent qualified accounting review (DR-FIN-04) and the net-pool, rounding, tax, FX and reserve fields; presented separately in the [decision record](../governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-17--owner-direction-on-the-phase-2-review-30-november-2026).

    A content view/like is a candidate event, not an automatic payment entitlement.
    The backend defines and verifies qualified engagement; self-views, duplicates and suspicious
     patterns may be excluded or held.
    Points are non-cash records until an approved settlement policy creates a monetary obligation.
    Eligible revenue must be collected and reconciled before funding any reward pool.
    No user or creator is compensated for Google ad clicks or ad impressions.
    Rewards are variable; no fixed cash-per-view promise without an approved funded model.
    Appeals, reversals, disputes and sanctions must be recorded and reviewable.



9. Security and privacy principles

> **Full-product amendment, section 9 (owner direction DEC-P2-17, 30 November 2026).** Use all 49 DOC-203 rows and DOC-206 controls, named independent reviews and privacy schedule by category/purpose. This replaces the conflicting text below, which is kept as history (finding: principles do not assign verification owner or distinguish policy from evidence). Owner direction only: it is not a technical, security, legal or independent review signature. **Open external dependency:** Legal review of retention, residency and age policy; privacy deadline schedule (DEC-P2-17 section 4); presented separately in the [decision record](../governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-17--owner-direction-on-the-phase-2-review-30-november-2026).

    OWASP MASVS/MASTG for Flutter; OWASP ASVS 5.0 Level 2 baseline for Django web/API with
     risk-based extensions.
<PARSED TEXT FOR PAGE: 4 / 5>
   Server-side authorization for every protected object and financial action.
   Privileged MFA, session revocation, secure credential storage, least privilege and audit logs.
   Secure media upload, content-rights verification, reporting and takedown procedures.
   Data minimization, retention schedule, consent records and local legal review before launch.
   Payout release requires separate provider, regulatory, fraud and financial-control approvals.



10. Non-functional expectations

> **Full-product amendment, section 10 (owner direction DEC-P2-17, 30 November 2026).** Use 320/375/390 mobile, 200% text, keyboard/focus/screen-reader and low-bandwidth scenarios; derive production capacity from actual #274 measurements. This replaces the conflicting text below, which is kept as history (finding: sLO and accessibility are intentions with no target environment or completed acceptance). Owner direction only: it is not a technical, security, legal or independent review signature. **Open external dependency:** Production capacity from the #274 measurement and the production infrastructure design; presented separately in the [decision record](../governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-17--owner-direction-on-the-phase-2-review-30-november-2026).

Area                                               Requirement / acceptance approach

Security                                           Documented threat model and MASVS/ASVS
                                                   evidence; no unresolved release-blocking issues
Availability                                       Set measurable SLO after pilot load testing
Performance                                        Measure API latency and video startup across
                                                   Liberian networks
Accessibility                                      Keyboard access, screen-reader semantics,
                                                   contrast, captions where applicable
Reliability                                        Idempotent event processing, backup restore
                                                   and rollback exercises
Maintainability                                    Modular Django, documented APIs, CI/CD,
                                                   reviewed code
Observability                                      Audit, metrics, error tracking, abuse alerts and
                                                   cost dashboards




11. External dependencies and constraints

> **Full-product amendment, section 11 (owner direction DEC-P2-17, 30 November 2026).** Retain R2/FFmpeg and RabbitMQ; require exact provider sandbox protocol, written store purchase-channel confirmation and legal/entity/residency decision. This replaces the conflicting text below, which is kept as history (finding: provider coverage, store payment policy and legal/entity facts are unconfirmed). Owner direction only: it is not a technical, security, legal or independent review signature. **Open external dependency:** Provider sandbox protocols, written store purchase-channel confirmation and legal/entity/residency decision; presented separately in the [decision record](../governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-17--owner-direction-on-the-phase-2-review-30-november-2026).

   Private Cloudflare R2 plus Content FFmpeg processing (approved OD-07): verify actual costs,
    processor terms and operational acceptance before production. Cloudflare Stream is superseded
    for R1 VOD; live streaming remains outside R1.
   Google AdMob/AdSense: publisher and app approval are not guaranteed; review policy before
    production.
   Payment providers: verify Liberia coverage, business onboarding, webhooks, bulk
    disbursements and fees.
   Mobile store accounts, testing devices, moderation capacity, legal advice and security
    assessment require funding.



12. Product acceptance criteria for R1

> **Full-product amendment, section 12 (owner direction DEC-P2-17, 30 November 2026).** Require every full-product Must journey by Phase 10 and signed acceptance by Phase 11; Phase 2 requires complete designs/contracts and genuine Stage 1/2 decisions. This replaces the conflicting text below, which is kept as history (finding: r1 acceptance excludes much approved scope and confuses architecture and runtime gates). Owner direction only: it is not a technical, security, legal or independent review signature.

   A viewer can securely register and consume approved content on supported pilot devices.
   A creator can upload authorized content and view a server-computed points statement.
   Unauthorized users cannot modify another creator’s media or balances.
   Suspicious events are rejected or held and leave an audit trail.
   Moderators can process reports and appeals with attributable decisions.
   The platform can restore from backup and roll back a release.
   Pilot cost, playback and fraud metrics are collected for go/no-go review.



13. Open decisions requiring approval

> **Full-product amendment, section 13 (owner direction DEC-P2-17, 30 November 2026).** Do not re-ask approved structure or requirement sets; decide only remaining #136..139 values and detailed policy decisions individually. This replaces the conflicting text below, which is kept as history (finding: some open decisions already approved A-J/GD/FP sets; others still lack precise proposals). Owner direction only: it is not a technical, security, legal or independent review signature.

   Product name, brand, legal entity and intended countries of operation.
<PARSED TEXT FOR PAGE: 5 / 5>
   Precise qualified-view threshold, points formula and anti-abuse rules.
   Creator eligibility, age limits, identity evidence and content licensing policy.
   Pilot cohort size and whether iOS is mandatory for the first pilot.
   Privacy retention schedule, moderation policy and dispute process.
   Advertising placement strategy and launch budget cap.
   Revenue-sharing allocation, reserves, payout threshold and provider (later).



14. Stage 1 approval record

> **Full-product amendment, section 14 (owner direction DEC-P2-17, 30 November 2026).** Collect actual product/technical/security decisions against source hashes and this section manifest, plus sanitized research findings or explicit scoped waiver. This replaces the conflicting text below, which is kept as history (finding: pending signature table is not acceptance of detail or research). Owner direction only: it is not a technical, security, legal or independent review signature. **Open external dependency:** Actual product, technical and security section signatures and DOC-003 research findings; presented separately in the [decision record](../governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-17--owner-direction-on-the-phase-2-review-30-november-2026).

Approver                           Decision                           Date

Product owner                      Pending                            —
Technical lead                     Pending                            —
Security reviewer                  Pending                            —




APPROVED SCOPE BASELINE — Decision DEC-001
Decision recorded: 28 October 2026 | Decision authority: Product owner (user confirmation in
project discussion) | Status: Approved for initial MVP scope only.

Included in Release 1: secure accounts; creator profiles; original video upload and playback; server-
verified views and likes; a non-cash points dashboard; content moderation and reporting.
Supporting security, audit, privacy, and operational controls are required for release readiness.

Deferred: business discovery/verification; event ticketing; real-money creator/business payouts.
These remain part of the long-term product scope and must be documented and designed with
independent release gates. No commitment to implement them in the 16-week pilot.

Approval is not approval of all detailed specifications, a qualified-view formula, provider contracts,
regulatory compliance, cash rewards, budget, or public launch. Those decisions remain pending.

Change control and traceability
Changes to Release 1 scope require a new decision-log entry, impact assessment (schedule, budget,
security, testing), updated PRD/SRS requirement IDs, updated tracker, and product-owner approval.
Each requirement must map to implementation tickets, test cases, threat controls, and release
evidence.
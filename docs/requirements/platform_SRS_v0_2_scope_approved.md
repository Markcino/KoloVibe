> Source: platform_SRS_v0_2_scope_approved.docx (text export; original formatting, formulas and embedded images are not included). Original review status is retained.

> **Current authority — 30 November 2026:** [DEC-P2-01..15](../governance/Owner_Decisions_Phase2_2026-11-30.md) approves scoped engineering decisions and provisional sandbox defaults; [derived policy](../architecture/PHASE-02_Provisional_Policy.yaml) is canonical for those values. Older statements that every value/provider direction is unset are historical where superseded. No blanket detailed-section approval, completed research, legal/accounting assurance, live activation or Phase 3 authorization is inferred.

> **Full-product reconciliation — 30 November 2026 (DEC-P2-17):** the owner accepted the recommended direction of all 27 section workpapers. Each section below now opens with its amendment; the original export text under it is history where it conflicts. Sections with an open external dependency say so. No section is signed.

> Document control (DOC-002): **Detail status: Draft — owner decision pending (#133).** The v0.2 filename retains a v0.1 export body; version resolution and section decisions are in [the review manifest](detail_baseline_review.csv). [DEC-001 approval interpretation](platform_documentation_register_and_DEC001.md#approval-interpretation) applies. No signature or approval date is added.

<PARSED TEXT FOR PAGE: 1 / 7>
SOFTWARE REQUIREMENTS SPECIFICATION
Flutter mobile + Django templates web + Django REST Framework | Creator-content pilot R1

Version 0.1 — Working draft | 28 October 2026 | Approval status: Pending



1. Purpose, scope and conventions

> **Full-product amendment, section 1 (owner direction DEC-P2-17, 30 November 2026).** Keep immutable source export as historical detail candidate; govern active scope by FP-000 and mandate, then owner explicitly approves section decisions. This replaces the conflicting text below, which is kept as history (finding: r1-only language and v0.1 body under v0.2 filename conflict with mandate). Owner direction only: it is not a technical, security, legal or independent review signature.

This specification translates the proposed R1 PRD into testable system requirements. Each item has
an identifier, verification criterion and priority. Later-release requirements are recorded as
interfaces or exclusions, not committed R1 functionality.



2. System context and technology

> **Full-product amendment, section 2 (owner direction DEC-P2-17, 30 November 2026).** Use twelve bounded contexts, Django without DRF, RabbitMQ, private R2/FFmpeg, PostgreSQL and Swarm/host Nginx/Cloudflare. This replaces the conflicting text below, which is kept as history (finding: eight services and Django REST Framework contradict approved stack). Owner direction only: it is not a technical, security, legal or independent review signature.

Flutter mobile clients and the moderator/administrator-only Django-rendered web console
communicate with eight Django/DRF services. Owning services enforce authorization, engagement
qualification, non-cash points and audit events. PostgreSQL is authoritative; RabbitMQ/Celery
handle background processing. Private Cloudflare R2 stores media and a Content FFmpeg worker
processes VOD; AWS is the staging target. Environments and credentials remain separate.

Record alignment only: fixed R1 stack, ADR-007 and approved OD-07. This corrects obsolete
Redis/managed-video wording; it does not approve the remaining SRS details or a production release.



3. Actors and trust boundaries

> **Full-product amendment, section 3 (owner direction DEC-P2-17, 30 November 2026).** Use live Identity session, signed audience-specific service identity and owner object checks; scoped staff grants and membership revocation on every action. This replaces the conflicting text below, which is kept as history (finding: actor table omits memberships, Finance SoD and Identity Notifications dispatcher boundary). Owner direction only: it is not a technical, security, legal or independent review signature.

Actor                             Trust level                         Access

Anonymous visitor                 Untrusted                           Public approved content only
Viewer                            Authenticated, untrusted            Own profile and public
                                  client                              content
Creator                           Authenticated, untrusted            Own media and read-only own
                                  client                              points
Moderator                         Privileged                          Assigned moderation
                                                                      workflows
Administrator                     Highly privileged                   Limited admin operations
                                                                      with MFA and audit
Background worker                 Service identity                    Explicit queue/task and data
                                                                      permissions
Ad/payment provider               External system                     Signed/validated integration
                                                                      only




4. Functional requirements and verification

> **Full-product amendment, section 4 (owner direction DEC-P2-17, 30 November 2026).** Retain FR ids; add approved-set trace links, per-operation schemas and exact financial/recipient/privacy state checks. This replaces the conflicting text below, which is kept as history (finding: fR-001..20 alone omit full-product contract details and provider outcome races). Owner direction only: it is not a technical, security, legal or independent review signature.

ID                       Requirement                 Verification              Priority

FR-001                   Registration — The          Attempt valid,            Must
                         system SHALL register       duplicate and
                         a user after validated      malformed
                         required fields and         registrations.
                         enforce unique
                         account identifiers.
<PARSED TEXT FOR PAGE: 2 / 7>
FR-002   Authentication — The      Failed-login rate test;   Must
         system SHALL              revoked session
         authenticate accounts,    cannot access
         rate-limit failed         protected API.
         attempts and support
         session/token
         revocation.
FR-003   Authorization —           Cross-account             Must
         Every protected           IDOR/BOLA tests deny
         endpoint SHALL            access.
         enforce server-side
         role and object-level
         authorization.
FR-004   Creator onboarding —      State transitions         Must
         The system SHALL          require permitted
         track creator             actor and audit.
         verification states and
         reviewer decisions.
FR-005   Upload initiation —       Malicious                 Must
         The system SHALL          type/oversize/other-
         validate content          user upload rejected.
         ownership, type, size
         and authorization
         before issuing upload
         permission.
FR-006   Publishing — Only         Pending/removed           Must
         content passing           media cannot be
         required moderation       publicly listed.
         states SHALL become
         publicly discoverable.
FR-007   Playback — The            Unauthorized private      Must
         system SHALL              content cannot be
         provide authorized        streamed.
         playback URLs and
         record telemetry
         separately from
         financial records.
FR-008   Likes — The system        Repeated request does     Must
         SHALL prevent             not double count.
         duplicate active likes
         per account/content
         combination.
FR-009   View events — The         Replay event cannot       Must
         system SHALL accept       double-credit.
         playback evidence as
         untrusted input and
         process events
         idempotently.
FR-010   Qualification — The       Self-engagement/          Must
         server SHALL apply        velocity test yields
         versioned                 correct hold/rejection.
         engagement rules and
<PARSED TEXT FOR PAGE: 3 / 7>
         flag suspicious
         patterns.
FR-011   Points ledger —           Balance recomputes        Must
         Eligible points SHALL     from entries; no direct
         be recorded as            client mutation.
         auditable append-only
         entries with
         adjustment events.
FR-012   Points display —          Creator A cannot see      Must
         Creators SHALL see        creator B private
         their own eligible,       ledger.
         pending and reversed
         points without
         implied cash
         equivalence.
FR-013   Content reporting —       Report enters             Must
         Authenticated users       moderation queue
         SHALL report content      and is audited.
         with category and
         reason subject to
         abuse limits.
FR-014   Moderation —              Decision and appeal       Must
         Moderators SHALL          history are
         record decision,          immutable/audited.
         rationale, time and
         actor; appeals SHALL
         be traceable.
FR-015   Audit — Privileged        Audit includes            Must
         actions and reward        actor/action/object/tim
         adjustments SHALL         e/outcome.
         generate structured
         audit events.
FR-016   Advertising               Ad event produces         Must
         separation — Ad           zero reward entries.
         impression/click
         events SHALL NOT
         trigger creator points
         or cash credits.
FR-017   Privacy requests —        Request and               Must
         Users SHALL have a        resolution tracked.
         documented workflow
         to request data
         access/deletion subject
         to retention
         obligations.
FR-018   Admin MFA —               MFA absent blocks         Must
         Privileged operators      privileged action.
         SHALL complete MFA
         before sensitive
         operations.
FR-019   Observability — The       Alerts and dashboard      Must
         system SHALL emit
<PARSED TEXT FOR PAGE: 4 / 7>
                 health, error, security   smoke tests.
                 and cost-relevant
                 telemetry.
FR-020           Ads integration —         Test ads only before    Should
                 Production ads SHALL      release approval.
                 be gated behind
                 policy, privacy and
                 publisher approval
                 checks.

4.1 Administration web console — R1 addendum (pending DEC entry and product-owner approval)

> **Full-product amendment, section 4.1 (owner direction DEC-P2-17, 30 November 2026).** Preserve as-built tested console behavior; extend approved domain queues behind exact grants/MFA, no public regular-user console or implicit role/ledger mutations. This replaces the conflicting text below, which is kept as history (finding: console addendum calls several already-built controls pending and retains obsolete R1 prohibitions). Owner direction only: it is not a technical, security, legal or independent review signature.

The Django-rendered web client is an administration console for moderators and administrators
only. It has no landing page and no public, viewer or creator routes. Each requirement below
relies on gateway/service contracts; where a contract does not yet exist, the console SHALL show
"Not available in R1" and SHALL NOT substitute guessed endpoints, partial data or client-side
authorization.

ID       Requirement                                    Verification                          Priority

FR-021   Console boundary — The web client SHALL       Route matrix test: removed routes     Must
         serve only /login, MFA, /admin/*, health      return 404; anonymous users reach
         and static assets. Anonymous access is        only sign-in/MFA.
         limited to sign-in and MFA challenge.

FR-022   Privileged session — Access SHALL use         Tests for missing/lapsed MFA,         Must
         password then MFA. Every admin request        changed or revoked role/account,
         SHALL revalidate identity, role, MFA and      15-minute absolute and 30-minute
         session state. Sessions SHALL expire at       idle expiry, cookie attributes.
         15 minutes absolute and 30 minutes idle;
         credentials stay server-side and encrypted.

FR-023   Moderation queues — Authorized            Pagination, ordering, duplicate and   Must
         operators SHALL page the video, report        cursor-tamper tests; record absent
         and appeal queues with bounded, forward-      from page returns 404.
         only cursors and inspect each record.

FR-024   Moderator assignment — Moderators SHALL       Unassigned moderator receives 403     Must
         see and decide only assigned queues,          on read and decision; admin
         enforced by the moderation service.           supervision path tested.
         Until the service provides assignment
         authorization, moderator decisions are
         denied.

FR-025   Moderation decisions — Decisions SHALL       CSRF failure, replay with the same    Must
         be CSRF-protected POSTs carrying a            key, conflicting decision, missing
         stable Idempotency-Key and recorded           audit record.
         rationale. Video: publish/reject/remove;
         report: dismiss/remove; appeal: deny/
         restore. Repeats yield one state
         transition and one audit record.

FR-026   Reviewer content inspection — The            Reviewer detail contract test;        Must
         moderation service SHALL expose a             unauthorized and out-of-scope reads
         reviewer detail read (metadata, rights        denied and audited; no raw storage
         status, report history, prior decisions       URLs exposed.
         and short-lived authorized preview) for
         each queue record.

FR-027   Operational visibility — The service         Counts match fixtures; held          Must
         layer SHALL provide queue totals, status      accounts and statuses are
         filters beyond open/review, and active        authorization-scoped.
         fraud holds for the dashboard.

FR-028   Audit read — Administrators and             Role-scoped read tests; filters       Must
         moderators SHALL read audit events            bounded; no edit/delete path;
         through a read-only, filtered, paginated      sensitive fields redacted.
         contract scoped by role (moderators: own
         actions).

FR-029   Administrative points review — The           Balance recomputes from ledger;       Should
         console SHALL show read-only balances,        no write endpoint reachable from
         history and reversal-review state for         the web client; non-administrators
         administrators. Award and reversal            receive 403.
         execution remain with the rules engine;
         no cash value is shown.

FR-030   Own account — Operators SHALL view and        Profile, password change (clears      Must
         update their profile, change password,        session), session list/revoke and
         list/revoke their own sessions and log        logout tests; cross-user revoke
         out.                                          denied.

NFR-015  Web console hardening — Admin pages SHALL     Header, cache and template-escape     Must
         autoescape content, send no-store and         tests; ASVS 5.0 L2 trace WEB-SEC-*;
         security headers, use fixed non-              keyboard and 390px layout checks
         enumerating errors, be responsive and         (NFR-011).
         keyboard accessible.




5. Quality and security requirements

> **Full-product amendment, section 5 (owner direction DEC-P2-17, 30 November 2026).** Map every NFR to DOC-206 with target environment, actual evidence and accountable reviewer; use measured SLO proposals and real accessibility/security/DR acceptance. This replaces the conflicting text below, which is kept as history (finding: nFR evidence mixes intentions, existing unit tests and independent certification). Owner direction only: it is not a technical, security, legal or independent review signature.

ID                       Category                          Acceptance condition

NFR-001                  OWASP MASVS                       Applicable mobile controls
                                                           verified using documented
                                                           MASTG tests.
NFR-002                  OWASP ASVS                        Applicable ASVS 5.0 Level 2
                                                           controls traced to Django
                                                           implementation/tests.
NFR-003                  Transport                         Public and sensitive internal
                                                           traffic protected by validated
                                                           TLS.
NFR-004                  Secrets                           No secrets in source control,
                                                           client bundles or logs; rotation
                                                           documented.
NFR-005                  Storage                           Tokens stored via platform
                                                           secure storage; sensitive
                                                           database access restricted.
NFR-006                  CSRF/XSS                          Django CSRF protection and
                                                           contextual output escaping;
                                                           restrictive CSP.
NFR-007                  API abuse                         Rate limits, payload validation,
                                                           pagination bounds and
                                                           authorization checks.
NFR-008                  Backups                           Encrypted backups and
                                                           documented restore exercise
                                                           before pilot.
NFR-009                  CI/CD                             Protected branches, review,
                                                           automated tests and
                                                           dependency/secret scanning.
NFR-010                  Performance                       Measure response time,
                                                           playback startup and error
                                                           rates; set targets after
                                                           baseline.
NFR-011                  Accessibility                     Responsive and accessible
                                                           controls; test with keyboard
                                                           and screen reader.
NFR-012                  Data privacy                      Minimize collection, log
                                                           consent, publish retention and
<PARSED TEXT FOR PAGE: 5 / 7>
                                                                    incident processes.
NFR-013                         Resilience                          Idempotent engagement
                                                                    processing; retry and dead-
                                                                    letter strategies.
NFR-014                         Audit integrity                     Restrict audit edits and retain
                                                                    protected copies outside
                                                                    primary application access.




6. Data model — preliminary

> **Full-product amendment, section 6 (owner direction DEC-P2-17, 30 November 2026).** Owning migrations are authority for built databases; target ERDs document immutable monetary postings, source uniqueness, snapshot hashes, inventory locks and privacy holds. This replaces the conflicting text below, which is kept as history (finding: preliminary entity list omits domain ownership, inbox/outbox and finalized eligible snapshot). Owner direction only: it is not a technical, security, legal or independent review signature.

Entity                                            Important fields / constraints

User                                              id, status, contact identifier unique, created_at
RoleAssignment                                    user_id, role, scope, active; no implicit
                                                  superuser
CreatorProfile                                    user_id unique, verification_state, reviewed_by
MediaAsset                                        owner_id, rights_status, moderation_status,
                                                  storage_ref
EngagementEvent                                   event_id unique, viewer_id, media_id,
                                                  event_type, risk_flags
QualificationDecision                             event_id unique, ruleset_version, outcome,
                                                  rationale
PointsEntry                                       id, creator_id, source_event_id, delta, state,
                                                  timestamp; append-only
ModerationCase                                    reporter, media_id, category, status, reviewer,
                                                  decision
AuditEvent                                        actor, action, resource, outcome, timestamp,
                                                  correlation_id
AdRevenueRecord                                   provider, statement_period, collected_amount,
                                                  reconciliation_status; later
MonetaryJournal                                   double-entry journal, idempotency key; later,
                                                  separate from points




7. API interface — preliminary contracts

> **Full-product amendment, section 7 (owner direction DEC-P2-17, 30 November 2026).** Keep old table historical; DOC-205 is sole method/path/schema authority, with planned status preserved and capability-gated promotion. This replaces the conflicting text below, which is kept as history (finding: candidate /media and /creator paths drift from actual Gateway and duplicate DOC-205). Owner direction only: it is not a technical, security, legal or independent review signature.

Method / path                   Purpose                             Authorization

POST /api/v1/auth/login         Authenticate                        Anonymous with throttling
POST /api/v1/auth/logout        Revoke session                      Authenticated
GET /api/v1/me                  Own account                         Authenticated
POST /api/v1/creator/apply      Apply for creator status            Authenticated
POST /api/v1/media/uploads      Request authorized upload           Verified creator
GET /api/v1/feed                Approved content feed               Public / policy
POST /api/v1/media/{id}/likes   Like approved content               Authenticated
POST                            Submit untrusted playback           Authenticated / abuse controls
/api/v1/media/{id}/engageme     event
<PARSED TEXT FOR PAGE: 6 / 7>
nt
GET /api/v1/creator/points         Own points statement                Creator, own records
POST                               Report content                      Authenticated
/api/v1/media/{id}/reports
POST                               Moderation decision                 Moderator with MFA policy
/api/v1/moderation/{id}/deci
de

Endpoint names are design candidates, not a finalized OpenAPI contract. API semantics, rate limits,
schemas, versioning and CSRF/session strategy must be reviewed in Stage 2.



8. High-risk abuse test scenarios

> **Full-product amendment, section 8 (owner direction DEC-P2-17, 30 November 2026).** Use all 49 threats and extend negative scenarios for deleted/held comment leakage, push rebind, consent revoke, poison image, duplicate/refund/late-payment races. This replaces the conflicting text below, which is kept as history (finding: abuse list lacks comments, notifications, images, consent and financial duplicate races). Owner direction only: it is not a technical, security, legal or independent review signature.

    Alter creator_id in a points request: server must ignore or reject any client-defined beneficiary.
    Replay identical engagement event: one qualification outcome and at most one points entry.
    Create many accounts/devices and rapidly replay a video: rate/risk controls flag or hold activity.
    Attempt to upload content to another creator’s account: access denied and audited.
    Access another creator’s points endpoint: no cross-account disclosure.
    Forge an administrator role in a request: server rejects.
    Send ad click/impression callbacks: no reward credit generated.
    Repeat a moderator action: consistent state transition, attributable audit record.
    Restore from backup and verify audit/ledger integrity in staging.



9. Requirement traceability template

> **Full-product amendment, section 9 (owner direction DEC-P2-17, 30 November 2026).** Use the 71-feature canonical matrix and exact approved 102-set IDs; weakest-link classification remains authoritative. This replaces the conflicting text below, which is kept as history (finding: template status cells are stale and not the canonical full-product chain). Owner direction only: it is not a technical, security, legal or independent review signature.

Requirement          Threat / control     Implementation         Test evidence     Status

FR-003               ASVS                 Pending                SEC-API-003       Not started
                     authorization /
                     BOLA
FR-009/010           Fraud and replay     Pending                ENG-REPLAY-001    Not started
FR-011               Ledger integrity     Pending                LEDGER-001        Not started
FR-016               Ad policy            Pending                ADS-001           Not started
                     boundary
NFR-001              MASVS                Pending                MOB-SEC-*         Not started
NFR-002              ASVS 5.0             Pending                WEB-SEC-*         Partial: scoped automated evidence; independent review pending
FR-021/022/NFR-015   Admin console        Pending                WEB-ADM-*         Implemented; automated evidence, owner acceptance pending
                     boundary, MFA
                     session
FR-023/025/030       Queue paging,        Pending                WEB-ADM-*         Implemented; automated evidence, owner acceptance pending
                     decisions, account
FR-024/026/027       Assignment, detail,  Pending                BE-MOD-WEB-*      Implemented; service/HTTP evidence, owner acceptance pending
                     counts (backend)
FR-028/029           Audit read, points   Pending                BE-AUD-WEB-*,     Implemented; service/HTTP evidence, owner acceptance pending
                     review (backend)                            BE-PTS-WEB-*


Web evidence mapping and execution records: `tests/security/README.md`. Browser keyboard/390px evidence
addresses NFR-011 for the administration console only. Full ASVS L2 acceptance, real staged R2 preview,
audit retention/redaction policy, and assignment model/SLAs remain open; no owner sign-off is implied.

10. Release criteria and exclusions

> **Full-product amendment, section 10 (owner direction DEC-P2-17, 30 November 2026).** Use mandate eleven-phase gates; preserve live funds/ads/store/production approval gates and Stage 1/2 signatures. This replaces the conflicting text below, which is kept as history (finding: pilot exclusions incorrectly remove approved domains and can be mistaken for permanent gates). Owner direction only: it is not a technical, security, legal or independent review signature.

    Every Must requirement is tested and accepted by the product owner.
    Applicable security controls have evidence; no unresolved release-blocking issues.
    Backup restore, deployment rollback, moderation response and alert escalation are
     demonstrated.
    Pilot cohort, cost limits, support ownership and incident stop conditions are approved.
    No live cash payout, ticket checkout or business-reward settlement is enabled in R1.
    The web console excludes a landing page, public/viewer/creator pages, role administration,
     points award/reversal execution and payouts.
<PARSED TEXT FOR PAGE: 7 / 7>
11. Open specification questions

> **Full-product amendment, section 11 (owner direction DEC-P2-17, 30 November 2026).** Apply A-J/GD rulings without re-asking; retain only remaining category retention, eligibility, SLO and provider/legal commitments in DOC-209/per-area decision registers. This replaces the conflicting text below, which is kept as history (finding: session, media and platform questions include decisions already made; legal/scale/retention remain open). Owner direction only: it is not a technical, security, legal or independent review signature. **Open external dependency:** Legal retention and eligibility, production SLO and provider/legal commitments; presented separately in the [decision record](../governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-17--owner-direction-on-the-phase-2-review-30-november-2026).

   Define qualified view: watch-time, repeat limits, viewer eligibility, handling offline playback.
   Decide whether likes influence points and how gaming is limited.
   Choose session model for Flutter and Django web; specify token lifetimes and revocation.
   Choose media upload/streaming provider and signed URL expiration.
   Specify age restrictions, data retention, moderation SLAs and rights evidence.
   Determine pilot scale, Android/iOS scope and actual operating budgets.
   Define moderator assignment/scope model and moderation SLAs for the web console (FR-024).
   Define audit-read redaction rules and retention for the web console (FR-028).



12. Approval

> **Full-product amendment, section 12 (owner direction DEC-P2-17, 30 November 2026).** Actual product, technical and security leads sign Stage 1 against exact revision and conditions; Stage 2 sponsor/architect/security and independent accountant separately. This replaces the conflicting text below, which is kept as history (finding: approval table empty; cannot sign on behalf of assigned owner). Owner direction only: it is not a technical, security, legal or independent review signature. **Open external dependency:** Actual Stage 1 and Stage 2 signatures and the independent accountant; presented separately in the [decision record](../governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-17--owner-direction-on-the-phase-2-review-30-november-2026).

Role                              Status                             Date

Product owner                     Pending                            —
Technical lead                    Pending                            —
Security reviewer                 Pending                            —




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
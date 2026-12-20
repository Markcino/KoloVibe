# KoloVibe privacy closure matrix

**Revision:** 6 December 2026  
**Scope:** FP-PV-01 to FP-PV-05  
**Verdict rule:** overall closure is PASS only when engineering, required runtime acceptance, required policy/legal
approval, deployment and rollback evidence all pass. BLOCKED, NOT RUN, SKIPPED and PARTIAL do not count as PASS.

## Authority and limitations

- Governing authorities: the full application mandate, Decision C, ADR-020, DEC-P2-04, DEC-P2-18 and their canonical
  issue records.
- Canonical issues: #136, #152, #273, #310, #144 and #165. Dependencies include #309, #384 and #388.
- The complete `KVB-LCF-001` file was not present in the repository or attachment. This matrix uses only the framework
  clauses supplied in the assignment: platform minimum 13, financial eligibility 18+, mandatory youth safeguards,
  international availability not proving compliance, and framework requirements not authorizing production
  enforcement or publication.
- This is an evidence reconciliation, not a competing policy, legal approval, production authorization or store
  submission.

## Framework reconciliation

| Requirement | Reconciled treatment | State |
| --- | --- | --- |
| Minimum platform age | 13 is a requirements-development floor | Not enforced; no age/assurance data is collected. Owner, regional counsel and store-rating approval remain required |
| Financial eligibility | 18+ and verified | Existing owner requirement DEC-P2-05; Identity/Finance age verification is not implemented |
| Youth safeguards | Mandatory release condition | PARTIAL: no minor/unknown-age advertising defaults; age, guardian, contact and creator-content controls are unresolved |
| International scope | Territory-specific assessment required | BLOCKED on operator, processor, region and country matrix |
| DEC-P2-18 schedule | Immediate disable/session revocation/public hide; 30-day recovery; irreversible start day 30; live completion day 33; backup age-out day 63; explicit immediate option within 72 hours | Engineering policy and reversible mechanism exist; legal validation, staging timing, cross-service immediate hide, backup job and production enforcement do not |
| Framework approval | Requirements development only | No destructive, deployment, production, publication or legal approval inferred |

## Five-feature closure matrix

| Feature | Governing trace and current implementation | Canonical issue / owner | Remaining acceptance evidence and decisions | Engineering | Runtime | Policy/legal | Overall |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **FP-PV-01** — Requests, admin review, holds and deactivation | Decision C, FR-017, #152; Identity owner request/re-authentication, administrator review, attributable holds, atomic local/test deactivation/session revocation and recovery provenance; Flutter and console journeys exist | #152 (unassigned); #310 has the merged reversible lifecycle slice under owner integration | Immediate cross-service hiding before distributed processing is not implemented; age/correction scope, real broker activation, device/console runtime acceptance and production policy remain open | **PARTIAL** | **NOT RUN / BLOCKED** | **BLOCKED #136/#165** | **BLOCKED** |
| **FP-PV-02** — Cross-service erasure and restore safety | Decision C, ADR-020; Identity jobs now name every owning participant: Engagement, Creators, Moderation, Content, Business, Finance, Events, Advertising and Points; producer/identity-bound signatures, per-service inbox/outbox idempotency, durable retained categories, Audit recovery ledger and R2 erasure path | #273 (new local participant slice claimed), #144 (restore drill) | Retention policy values, owner/legal treatment for every retained category, R2 delete permission and obsolete media, staging broker cut-over, real restore/recovery drill, processor copies and backup age-out. Points ledger remains never-compatible with completion until pseudonymisation is approved and implemented | **PARTIAL — FOCUSED LOCAL TESTS PASS** | **BROKER NOT RUN; STAGING BLOCKED** | **BLOCKED #136; EA-03** | **BLOCKED** |
| **FP-PV-03** — Access export and in-app view | Decision C 3.3; owner-only fresh re-authentication, per-service parts for all nine participants, expiry/purge, bounded total and 5,000-row categories, named withheld/truncated sets, no credentials/provider records, published outbox payload scrubbing, missing-part re-request and Flutter in-memory viewing/copy | #152 | Approved retrieval window and withholding categories; repeated forged/partial-service runtime failures; approved correction scope; real broker, device and cleanup acceptance | **PARTIAL — FOCUSED LOCAL TESTS PASS** | **BROKER / DEVICE NOT RUN** | **BLOCKED #136** | **BLOCKED** |
| **FP-PV-04** — Lifecycle, recovery, retention and completion notice | PR #405: closed-by-default reversible request-time deactivation/revocation, owner recovery, provenance and anti-reactivation controls. Restore-safe erasure recovery exists | #310 | Irreversible jobs, scheduled purge, backup expiry and production deadlines remain intentionally unavailable. Durable completion notice and GD-12 wording/channel are not implemented. Cross-service immediate hiding, staging day-30/day-33/day-63 measurement and restore acceptance are open | **PARTIAL** | **NOT RUN / BLOCKED** | **BLOCKED #136 and GD-12** | **BLOCKED** |
| **FP-PV-05** — Public privacy/legal resources and deletion access | Static terms/privacy/deletion pages, in-app external-link allowlist, Flutter privacy/deletion journeys and draft public/store policies exist | #165, #388 | Operator/controller, privacy/contact and child-safety contacts, hosting/region/processors, age assurance, accurate store disclosures, approved legal text, public hosting and device/store acceptance are missing | **PARTIAL** | **NOT RUN** | **BLOCKED #165/#388; EA-04** | **BLOCKED** |

### End-to-end trace

| Link | Reconciled state |
| --- | --- |
| Requirement | FP-PV-01 to 05 and FR-017; KVB clauses need a controlled copy before clause-level attestation |
| Architecture | Decision C, service ownership, signed event fan-out, outbox/inbox, Audit recovery; no cross-service transaction is claimed |
| Database | Identity jobs/parts/lifecycle; raw outbox/inbox ledgers for every participant; append-only Finance/Points controls preserved |
| Backend | Re-authentication, holds, deactivation, recovery, retention fail-closed, all service erasure/export handlers |
| API/Gateway | Owner/admin routes, strict response validators and full participant-service allowlists |
| Authorization | Account owner, fresh identity proof, privileged MFA/step-up, event producer/signature/audience/payload binding |
| Flutter/Console | Privacy settings, access view, deletion intake/status, holds/review; all new export services labelled. No age/recovery/completion UI is complete |
| Integration | Nine-service local contract and disposable broker harness added; current execution evidence is recorded below |
| Deployment | Not activated. Broker grants, queues, signing keys, workers and capabilities remain proposed/closed |
| Acceptance | Development tests are not staging, device, legal or production acceptance |

## Personal-data inventory

Durations shown as provisional are not production policy. “Retain” means no erasure completion is inferred; a legal-hold or
approved retention category remains fail-closed until configuration and evidence exist.

| Store or transfer | Purpose / owner | Collection and disclosure | Location / access | Trigger and provisional duration | Hold, erasure and export treatment |
| --- | --- | --- | --- | --- | --- |
| Gateway | Authentication forwarding and public/private projections; no domain store | Request metadata, bearer headers; discloses only signed peer responses | Gateway; role/capability checks and signed service identity | No domain retention; edge logs follow approved operations policy | No owned account data to erase; access only through owning services |
| Identity | Account, sessions, legal acceptance, privacy workflow, consent, device/notification bindings | Email, display name, credentials, security events, requests; only authorized owner/privileged paths and limited providers | Identity PostgreSQL | One-time/security expiry; 30/180-day provisional categories | Atomic revoke/deactivate; account tombstone and append-only evidence; exports exclude secrets |
| Creators | Creator profile/application/measures/onboarding | Declared profile and adult/rights attestations | Creators PostgreSQL | Events/appeals retention pending | Delete or de-identify profile/application-owned fields; retain named evidence; export own rows with withheld evidence |
| Content | Videos, metadata, uploads, images, processing and safety records | Creator-owned media; R2 objects and derivatives | Content PostgreSQL + private Cloudflare R2 | Deleted-media purge target 30 days; image quarantine unset | Worker deletes originals/renditions/posters first; de-identify protected video rows; export metadata, not files/secrets |
| Engagement | Likes, follows, shares, sessions, comments/blocks | Account interactions | Engagement PostgreSQL | Normal expiration for operational rows | Delete interactions; de-identify comments; retained qualified watches/fraud holds named |
| Points | Append-only non-cash ledger, receipts and counts | Creator/account IDs and non-cash evidence | Points PostgreSQL | Retention and pseudonymisation unresolved | No ledger deletion; `points_ledger` is never-compatible until reviewed pseudonymisation; export excludes values pending policy |
| Moderation | Reports, decisions, appeals, evidence and staff actions | User reports and administrator/moderator outcomes | Moderation PostgreSQL | Appeals proposed 12 months after closure; other periods pending | De-identify reporter fields, remove mutable private text where allowed, preserve named evidence and export only own safe rows |
| Audit | Append-only security/privacy delivery and recovery evidence | IDs, event kind, actor/subject and time; no credentials | Audit PostgreSQL; protected service reads | Operational audit proposed 12 months | Preserve append-only controls; restore-safe deletion journal is required; no broad console export |
| Business | Profile/memberships/listings/messages/reviews/verification | Business/team/customer data | Business PostgreSQL | Category-specific periods unresolved | Revoke mutable access; preserve owner/decision evidence; export own rows and withhold sensitive decisions |
| Finance | Payment, ledger, journal, provider, reconciliation, snapshots and allocations | Buyer/organizer/payee UUIDs and monetary evidence; no third-party bank/card fields in this build | Finance PostgreSQL, sandbox provider only | Seven-year financial value is proposed, not legal approval | Never mutate/delete append-only ledger; named retained evidence; export IDs/states but withhold amounts/provider evidence |
| Events | Organizers/members, events, reservations, orders, tickets/check-in and Finance facts | Account IDs, event/order/ticket operational evidence | Events PostgreSQL | Financial/ticket retention unresolved | Revoke mutable team authority; preserve retained ownership/order/ticket/verification evidence; export safe IDs/states, withhold content/credentials/amounts |
| Advertising | Advertiser/team, campaigns, creatives, reviews and budget/decision history | Account IDs and advertising records | Advertising PostgreSQL | Advertising 90/30-day candidates are proposed only | Revoke mutable team access; preserve named history; export safe campaign/creative rows, withhold content/budget/review evidence |
| Flutter device | Session/security storage, recent searches, UI settings, temporary export | Search history kept locally; export held in memory and only copied by explicit user action | Device | Recent searches 14 days; export object leaves memory on exit; clipboard persists under OS control | Clear local session on revoke/logout; no automatic export file/share; device permissions and secure storage need acceptance |
| R2/media | Originals, renditions, posters and shared images | Creator/upload owner and content references | Cloudflare R2; Content worker only | Deleted media purge target 30 days; quarantine/derivative values unresolved | Delete owned keys before database de-identification; obsolete-key scan; restore inventory and access-path invalidation |
| Queues/outbox/inbox/DLQ | At-least-once events and delivery integrity | Opaque IDs and integrity metadata; export data can travel on restricted Identity privacy queue but never into DLQ body/logs | RabbitMQ; named least-privilege exchanges | DLQ retention 14 days; authoritative obligation survives expiry | Idempotent inbox, bounded retries, no export payload in DLQ/log, producer re-requests current data for recovery |
| Logs, monitoring and audits | Security/operational diagnosis and accountability | IDs/codes, no credentials or personal export payloads | Service logs/audit stores; monitoring provider not selected | Application 30 days, security 180 days, audit 12 months proposed | Legal-hold attribution and minimization; purge jobs and alerts required before activation |
| Exports and caches | Temporary account-request assembly and in-app viewing | Owner's service-owned parts | Identity database, in-memory Flutter; no file by default | `KOLOVIBE_EXPORT_RETRIEVAL_SECONDS` has no approved default; purge on expiry/erasure | Owner-only fresh re-auth; purge parts while retaining dates; repeated retrieval audited; `reapply_exports` re-requests only missing data without replaying payloads |
| Backups | Disaster recovery | Copy of every store, including service databases and R2 inventory | Staging/production provider and region unset | Provisional 30-day copies; deletion target backup age-out day 63 | Restore-safe erasure journal must be reapplied before ingress; encrypted copy, keys and restore drill required |
| Third parties | Hosting, ingress, push, email, payment/ad processors | Only approved interfaces and minimum data | Cloudflare actual candidate; Firebase Push and Google Mobile Ads planned/test; payment/email/crash/production host unselected | Processor-specific retention/exit terms unresolved | DPA/transfer, subprocessors, incident/deletion instruction and public notice required; no unselected provider may be presented as active |

## EA-03 and EA-04 approval package

Research on 6 December 2026 verified the public existence of Liberia's 2026 personal-data Act and identified unresolved
commencement/transition, transfer, controller, retention, child and processor questions. It also verified current Apple and
Google deletion, age, creator-content and child-safety requirements. This is source research, not legal advice.

Counsel must return dated written findings on:

1. operative Liberian law/transition and controller/regulator/registration status;
2. lawful basis and separate consent for terms, privacy acknowledgement, marketing, advertising/measurement and guardians;
3. age assurance and 13–17 youth controls, Google Child Safety obligations, 18+ verified finance and store rating;
4. OVH/OCI/AWS/processor regions, transfer approval/mechanism, DPA terms and subprocessors;
5. DEC-P2-18 day 30/33/63 and 72-hour schedule, rights deadlines, backup/restore and retained categories;
6. exact retained Finance, Points, Events, Advertising, moderation, content and legal-claim categories and periods;
7. operator/contact, child-safety contact, approved public wording, CSAM response/evidence and completion-notice copy;
8. country/store-specific availability and consumer obligations.

## Decision wording awaiting authorized parties

The following is wording for an actual decision record, not an approval:

```text
After counsel review, approve for production the reviewed retention/residency policy revision
<id>, including its category schedule, DEC-P2-18 timing, backup expiry, processor regions,
transfer mechanism and legal-hold rules. No value is effective from a draft, sandbox fixture,
KVB framework statement or this matrix.
```

```text
Approve the minimum account age of 13, the defined 13–17 youth controls, the approved age-
assurance mechanism, and the truthful store age-rating answers, subject to any higher applicable
territorial requirement. Require verified age 18+ before financial eligibility.
```

```text
Approve deletion-completion notice version <id>, channel <channel>, copy digest <digest> and
provider configuration. The notice may be queued only after verified erasure completion with
the approved retained-category exceptions and must be deduplicated, retried, auditable and
cleaned up without manufacturing a completed state.
```

## Test and evidence record

The final verification section is updated from the commands actually run on the implementation revision. The authoritative
current result must not be replaced by CI on a different commit.
The current matrix (reconciled 19 December 2026 at `cea6766`) records 69 of 69 applicable traceability rows name an existing automated test;
naming a test is not acceptance evidence, and two explicitly excluded rows use `—` rather than claiming a test. The E14-reviewed
state (64 of 69) is kept at its reviewed commit.

| Evidence | Result |
| --- | --- |
| Identity privacy/lifecycle/export/recovery suite | **PASS — 86 tests** |
| Gateway privacy suite | **PASS — 18 tests** |
| Finance/Events/Advertising/Points privacy workers | **PASS — 23 tests** (6/6/5/6) |
| Governance, signing, retention, broker-policy and retry contracts | **PASS — 146 tests** |
| Disposable TLS PostgreSQL isolation | **PASS — 36 tests across twelve services**, with all service migrations applied |
| PostgreSQL backup/restore erasure drill | **PASS**: older deleted account restored, then erased/signed out again; all nine jobs and seven direct re-requests verified; repeat changes nothing |
| Nine-service TLS PostgreSQL + RabbitMQ erasure/export harness | NOT RUN. Twelve-service PostgreSQL migrations pass; RabbitMQ binary and container runtime are unavailable on this host. This does not count as runtime acceptance |
| Flutter export widget and privacy journey suite | **PASS — 147 tests** |
| Application security review of this diff | **No high-confidence actionable vulnerabilities found**; not qualified external assurance |
| Structure, compilation, migrations and whitespace | **PASS**: 12-service structure; Python compile; Identity migration check reports no changes; `git diff --check` passes |
| Staging, real R2 deletion, physical device, external legal review and store review | NOT RUN / BLOCKED |

## Final verdict

**Privacy closure: 0/5 overall.**

Engineering has advanced all five features, but none satisfies every mandatory runtime, policy/legal and release gate.
The implemented participant and export code is suitable for the next reviewed PR only after exact-branch verification.
Production retention, destructive erasure, backup expiry, completion notice, publication and deployment remain closed.

# Owner architecture review session: P2-E21 (Stage 2 architecture decisions)

> **Decided 2 December 2026 (DEC-P2-26, 05:48 UTC).** The owner confirmed P2-E21 **PASS at the architecture-design level** on merge commit `eea6bde` ([record](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-26--owner-confirmation-of-p2-e02-p2-e04-p2-e17-and-p2-e21)). The text below is the preparation record and is kept unchanged.

> **Corrected revision for your formal review (DEC-P2-24, 30 November 2026).** On 30 November at 13:30 UTC you accepted the recommended directions for this criterion, with the requirement to apply and verify the corrections before any verdict changes. They are recorded as [DEC-P2-24](../Owner_Decisions_Phase2_2026-11-30.md#dec-p2-24--owner-review-directions-for-e02-e04-e21-e17-e18-and-e14) and applied to the sources in section 6, whose hashes now identify the corrected files. While applying it I found that three DOC-209 rows (ADR-015, ADR-021, ADR-022) had been broken by unquoted commas in the section 2 reconciliation; they are repaired, and a test now checks that both registers are well formed. Section 5 stays empty: DEC-P2-24 is your direction, not your review verdict, and this criterion stays **BLOCKED** until you formally review the corrected revision. The [corrected acceptance package](PHASE-02_DEC-P2-24_Corrected_Acceptance_Package.md) lists every change.

**Prepared 30 November 2026 for Mark Allen Gbalazeh**, acting as architecture reviewer under DEC-P2-01. This is a **preparation pack**, not a review. It holds no signature or finding of yours and changes no verdict. P2-E21 stays **BLOCKED**, and the gate count does not change, until you review the exact revision below and record your decision. Phase 3, staging and production are unchanged. Nothing here approves a purchase, a region, mTLS rollout or any infrastructure change.

## Revision under review

The revision is the merge commit of the pull request that adds this pack. Its SHA exists only after merge, so name it in your decision. The file hashes in section 6 identify the content whatever the commit.

**What P2-E21 requires** (approved amendment, DEC-P2-15-A): all ADR-011 to ADR-022 direction and remaining-choice rows reconciled with the DEC-P2 decisions, plus an actual technical and security review. Pass condition: unapproved mTLS rollout, topology, region and budget, and policy selections are stated explicitly and never silently inferred. Runtime proof is due at the relevant Phase 3, 9 and 10 protocol, transport, rotation and HA checks. ADR-023 is included because DEC-P2-20 depends on it.

**How to use this pack.** For each ADR row in section 1, record ACCEPT, ACCEPT WITH CONDITION or REJECT for the **direction only**. The "Not approved" column lists what your acceptance does not cover. Then decide the open choices in section 3. Approved decisions (DEC-P2-01 to DEC-P2-22, DEC-P2-15-A, decisions A to J, GD-01 to GD-08) are not asked again.

## 1. Decisions you assess

| ADR | Direction recorded | Governing decisions | Not approved (stays explicit) | Remaining evidence | Recommendation |
| --- | --- | --- | --- | --- | --- |
| ADR-011 Gateway and internal access | Gateway is the only public API ingress; owning services accept only audience-bound service identities and enforce object permissions; the console has its own session and CSRF boundary | DEC-P2-02, DEC-P2-06 | Any extra public ingress | Route and network negative tests | ACCEPT |
| ADR-012 Service identity | Distinct per-peer HMAC plus verified TLS or private networks, replay prevention and scoped authorization | DEC-P2-06 | **Production mTLS rollout** (recommended for defense in depth after certificate lifecycle, rotation and failure tests) | Expired, wrong-audience and forged identity tests; issuer selection | ACCEPT. mTLS stays a proposed control under DEC-P2-24 (O-E21-2 a) until issuance, renewal, rotation, revocation and failure tests are documented and reviewed |
| ADR-013 Client sessions | Django-native session and MFA model and the Decision G one-use step-up, already approved | ADR-013 approval 2026-11-01, DEC-P2-06 | Implementation acceptance | DOC-206 execution evidence | ACCEPT (confirm only) |
| ADR-014 Nginx to Swarm transport | Host Nginx stays on a manager; any cross-host or sensitive upstream uses verified TLS or mTLS or a reviewed authenticated tunnel, never plaintext | DEC-P2-02, DEC-P2-06, DEC-P2-20 | **Exact VPS private transport** (INF-03, INF-07; no public VXLAN; any new dependency needs a decision) | Firewall audit, interception test | ACCEPT WITH CONDITION: private transport verified before production |
| ADR-015 Swarm control plane | Separate staging and production; three manager failure domains for production quorum, sized from evidence | DEC-P2-07, DEC-P2-20 (three schedulable managers, conditional) | **Exact plans, counts and quotes**; failure domains | #274 capacity proof, node-loss drill | ACCEPT WITH CONDITION: DEC-P2-20 preference stays conditional |
| ADR-016 PostgreSQL and DR | Per-service ownership, verified TLS, encrypted backups with WAL and PITR, isolated restore. RPO 15 min and RTO 4 h are retained targets, still unproven | DEC-P2-07, DEC-P2-20 (self-managed primary and standby, conditional; no RDS production) | **Provider and region**; any target change | Timed restore, failover and fencing tests | ACCEPT WITH CONDITION: targets stay unproven until measured |
| ADR-017 Observability and audit | Existing metrics, structured logs and Audit outbox; actionable alerts to a restricted owner-named channel; payload redaction; security Audit separate from operations logs | DEC-P2-07, DEC-P2-08 | **Tooling, footprint and cost** (INF-09); the alert channel and on-call | Redaction and synthetic incident tests (#145) | ACCEPT |
| ADR-018 Secrets and CI/CD | Protected branches, immutable digests, SBOM, provenance and signature checks, short-lived least-privilege CI credentials, Swarm secrets; production needs separate approval | DEC-P2-06, DEC-P2-07 | **Registry custody and production deploy credentials** (INF-12) | Unsigned-image rejection, rotation runbooks, ARM manifests (#147) | ACCEPT |
| ADR-019 Qualified views and Points | DEC-003 server-validated watch qualification, immutable rule versions, reasoned holds and reversals; likes and ad signals never mint reward or cash | DEC-P2-05 | **Every general-release threshold, expiry and dispute parameter** | Boundary tests; P2-E19 privacy decision for Points | ACCEPT |
| ADR-020 Retention and residency | Purpose and category retention, event-relative deletion triggers, restricted legal holds; unset categories block purge and activation | DEC-P2-04, DEC-P2-18 | **Production residency, lawful basis and processors** (legal advice, #136) | Deletion and hold tests | ACCEPT WITH CONDITION: legal review before production |
| ADR-021 Ingress HA and TLS | Keep host Nginx and Cloudflare ingress; production HA through separately managed failover ingress with an authenticated origin and no direct service route; named certificate ownership | DEC-P2-02, DEC-P2-06, DEC-P2-07, DEC-P2-20 | **Load-balancer spend or a new dependency** (INF-14) | Origin-bypass, expiry and failover tests | ACCEPT WITH CONDITION: F-E21-1 (section 2) |
| ADR-022 Contracts | DOC-205 and the catalogue are the only authorities; versioned majors; unknown source or version fails closed | DEC-P2-03, DEC-P2-08, DEC-P2-21, DEC-P2-22 | **Runtime promotion**, provider wire formats | Signed-envelope migration and failure injection in Phase 3 (#305, #311) | ACCEPT (design already passed under DEC-P2-22) |
| ADR-023 Production provider | DEC-P2-20: OVHcloud Option B, three VPS-3, conditionally preferred; OCI paid compute as fallback; production ceiling $1,000/year; staging separately funded | DEC-P2-19, DEC-P2-20 | **Purchase, region, exact plan and the full production budget**; any target achievement | Quotes, Liberia latency probes, #274 sizing, legal review (DR-INF-01 to 05) | ACCEPT WITH CONDITION: the detailed design stays PROPOSED |

## 2. Reconciliation done for this review, and findings

The amended criterion asks for the register rows to match the DEC-P2 decisions. These stale statements were corrected in this pull request. They are text corrections only, and no decision changed:

| Row | Before | After |
| --- | --- | --- |
| DOC-207 ADR-016 decision | "Propose RPO <=15 minutes and RTO <=4 hours for owner review" | Owner-retained targets under DEC-P2-07 and DEC-P2-20, unproven until measured |
| DOC-207 ADR-022 follow-ups | "approval pending #305/#141" | 1.3.0-review passed at design level under DEC-P2-22; runtime and migration work remain |
| DOC-209 ADR-015 remaining | Topology selection with no reference to DEC-P2-20 | Names the conditional three-manager preference and the remaining evidence |
| DOC-209 ADR-016 remaining | "Managed versus self-hosted production DB" | Names the conditional self-managed primary and standby, with no RDS production |
| DOC-209 ADR-022 remaining | "Exact1.2 review" | Design baseline passed; Phase 3 migration, promotion tests and failure injection remain |
| DOC-209 ADR-021 remaining | Ingress choice only | Adds the F-E21-1 reconciliation, applied under DEC-P2-24 |

| ID | Severity | Finding | Status |
| --- | --- | --- | --- |
| F-E21-1 | Low | ADR-021 describes the production HA candidate as "separately managed failover ingress". The DEC-P2-20 architecture uses Cloudflare Tunnel connectors on at least two managers, terminating at host Nginx, with no public 80/443 listener. The two can be read as the same design or as an extra load balancer, which INF-14 does not approve | **Applied under DEC-P2-24 (O-E21-1 a).** DOC-207 and DOC-209 ADR-021 now read: Cloudflare Tunnel connectors on at least two managers terminating at host-installed Nginx, authenticated origin, no public 80/443 listener and no load-balancer service |

## 3. Open design choices (your decision is needed)

| ID | Choice | Options | Recommendation |
| --- | --- | --- | --- |
| O-E21-1 | ADR-021 wording (F-E21-1) | (a) Restate the direction as Cloudflare Tunnel connectors on at least two managers terminating at host Nginx, authenticated origin, no public 80/443 listener and no load-balancer service, per DEC-P2-20; (b) keep "separately managed failover ingress" as a future option needing its own spend decision | **(a).** It matches the costed design and keeps any load balancer an explicit later decision |
| O-E21-2 | mTLS | (a) Keep it a proposed production control, decided only after certificate issuance, rotation and failure tests; (b) decide now | **(a).** HMAC plus verified TLS is already approved, and an mTLS decision needs lifecycle evidence that does not exist yet |

**Not E21 decisions:** exact region, plan, purchase and production budget lines (DR-INF-01 to 05, INF-01 to 14), the alert channel and on-call names, legal residency and lawful basis, and general-release Points parameters. They remain recorded open items with their own gates.

## 4. Review checklist

- [ ] ADR-011 to ADR-023 directions recorded
- [ ] "Not approved" items confirmed as explicit
- [ ] Register reconciliation in section 2 confirmed
- [ ] O-E21-1 and O-E21-2 decided

## 5. Your decision record (empty until you supply it)

| Field | E21 |
| --- | --- |
| Reviewer and role | |
| Exact commit and file hashes reviewed | |
| Review date (UTC) | |
| Verdict (PASS / FAIL / BLOCKED) | |
| ADRs accepted, conditioned or rejected | |
| Open choices O-E21-1 and O-E21-2 | |
| Findings and severity | |
| Conditions and due gate | |
| Signature or decision reference | |

This review is the owner's architecture review. It is not the independent security assurance that P2-E15 requires. Once you send your decision in words, it will be recorded as a DEC-P2 entry and any accepted choice will be applied.

## 6. Files and hashes for this revision

| Item | Path | SHA-256 |
| --- | --- | --- |
| ADR register | `docs/architecture/DOC-207_ADR_Register.csv` | `6df9010133ccc9c6a03ae0e16a846d737bff2bda7cac9fcc2196d075eef3ab3c` |
| Consolidated open decisions | `docs/architecture/DOC-209_Consolidated_Open_Decisions.csv` | `21dfbe978503d594bd750c94c8ccfc186fd308940834b7b09187192937931d7c` |
| Production OCI/OVH architecture (ADR-023) | `docs/architecture/PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md` | `8764e63a60b893c73f3fc49e7890a9197afd0fc7e03088a0184a741ad1451920` |
| Production and security assessment | `docs/architecture/PHASE-02_Production_and_Security_Assessment.md` | `5ffba73753de829cfb0f14f1623078eea34f60b9d39cd0e012a6da3aa6a8c4b2` |

If any of these files changes before you record your decision, the hashes no longer match and this pack must be refreshed.

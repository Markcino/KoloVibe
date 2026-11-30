# Production, recovery and security assessment

> DEC-P2-20 conditionally prefers three OVH VPS-3 managers with workloads, PostgreSQL primary/standby and three RabbitMQ quorum members; OCI paid fallback. Production-onlyUSD1000/year ceiling, AWS staging separately funded/unchanged. [Canonical design/cost/private-network gates](PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md) govern; targets/controls below remain mandatory and unproven.

30 November 2026; DEC-P2-02/06/07/08. **Design recommendation, not infrastructure approval or measured service guarantee.** Two staging VMs remain unchanged. No SSH or staging writes were performed by this task. Latest [PR #333](https://github.com/Markcino/KoloVibe/pull/333) records completed B/C/E-edge, incomplete A (101 samples/about 1.7h, no reservation change), prepared/unexecuted G and30 November SSH timeout. Gateway per-client configuration still requires unauthorized Plan D; #271/#274 remain open. Existing eight-service DB-role verification remains valid. No staging action is duplicated; root-only artifacts/credentials stay with that session.

## HMAC and mTLS

Retain distinct keys per caller and audience, verified TLS, canonical method/path/body/time/nonce signing, bounded clock skew, durable replay rejection for sensitive commands, overlapping versioned rotation and private service networks. Identity step-up is one-use and bound to session/purpose/resource/action; an owning service still checks current object rights. MFA is required for all privileged accounts. Mobile credentials stay in platform secure storage with refresh rotation/revocation; no private payloads in logs, notifications or analytics.

**Recommend production mTLS as additional peer authentication**, while retaining application HMAC/audience/authorization. It limits misuse of network access and binds a certificate to a workload; it does not replace object authorization or stop an authorized compromised producer. Stage a private CA, short-lived certificates, named workload SANs, trust bundle rotation, revocation/expiry alerts, TLS version/cipher policy and measured renewals. Avoid a service-mesh control plane on the constrained two-VM staging pair. A lightweight proxy or native verified TLS client is an option after a reviewed integration prototype. No certificate lifetime, new runtime or spending is chosen here. Review tests: wrong/expired/revoked certificate, wrong SAN/audience, untrusted CA, stale nonce, body/path mutation, rotation overlap and fail-closed behavior during CA outage. Architecture/security reviewer must approve that detailed rollout before deployment.

## Separate production recommendation

> **Superseded in detail on 30 November 2026** by the [canonical OCI/OVH production candidate](PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md) under DEC-P2-19. The AWS proposal from DEC-P2-17 section 7 is historical research. Security/recovery controls below remain mandatory; its larger HA bill of materials is a reference, not the current budget-fit recommendation.

Recommend three failure domains with a quorum of three Swarm managers and at least enough independent workers to survive loss of one failure domain while retaining 25% CPU/memory headroom at measured peak. Three is a proposed HA design, not authorized new VMs. Host Nginx remains on managers, fronted by a reviewed health-checked ingress arrangement behind Cloudflare. Origin authentication/allowlists, correct trusted-header handling and encrypted private upstreams are mandatory. A single manager/Nginx/DB/broker is a single point of failure and cannot be represented as 99.9% HA.

Prefer managed PostgreSQL Multi-AZ with PITR where region/legal/cost allow, otherwise separately staffed primary/standby/fencing/quorum operations with independent backup storage. Broker critical queues use a reviewed three-node quorum design on separate failure domains, confirms and durable post-commit ACK. R2 keeps private media and derivatives; FFmpeg workers have bounded CPU/memory/input budgets. No cross-service SQL access. Finance journal roles cannot update/delete posted lines; reconciliation/admin reads are audited.

## Capacity and cost worksheet

Region, residency approval, account-specific rates, peak demand, media size/duration, retention and provider commitments remain unknown. Therefore a dollar total would be fabricated. Obtain a dated supplier estimate for this exact bill of materials before approving production; do not use the current staging reservation as expected peak.

| Cost line | Proposed quantity / sizing basis | Monthly cost calculation / unresolved input |
| --- | --- | --- |
| Manager/Nginx hosts | 3 failure domains; size from orchestration/TLS/replay measurements | 3 × regional hourly rate × billed hours + storage/IP/transfer; region/type/quote pending |
| Worker hosts | N with N-1 failure-domain capacity; include media processing and maintenance concurrency | N × hourly rate × hours; peak profile and per-service p95/p99 CPU/RSS pending |
| PostgreSQL | Managed Multi-AZ or reviewed self-hosted HA; isolated roles/databases | primary+standby compute/storage/IOPS, backup excess and inter-AZ transfer; quote pending |
| RabbitMQ | 3 quorum members, bounded critical queue workload | member compute/storage/IO + inter-domain replication; queue size/peak rate pending |
| Ingress/Cloudflare | Health-checked ingress, origin protection and certificate operations | load balancer/health probes/traffic/plan/WAF rates; owner choice pending |
| R2/media | Originals/derivatives by actual retention, requests and retrieval pattern | GB-month + class A/B requests + processing worker cost; no assumed free workload |
| Recovery/observability | Encrypted independent backups/WAL + metrics/logs + alert delivery | retained GB, WAL/day, request/restore/transfer, monitoring host or managed rate |
| Operational cost | On-call, certificate/secret rotation, security/accounting/provider work | actual support/contract quotes; no unpaid staffing assumed |

Acceptance sizing: for each surviving node/failure domain, peak p95 CPU demand <=75% allocatable and peak RSS plus kernel/cache/replication/maintenance <=75% usable RAM; reservations must also fit rolling-update/migration jobs. Record p99 latency/error/queue-age at this load, degradation thresholds and a peak burst. Independently verify OOM/backpressure, node-loss recovery and capacity for replays/backups. Availability target is 99.9% monthly; define customer-visible request success at the gateway and count dependency outages. No uptime commitment without a measured SLI and owner-approved exclusions.

## Monitoring recommendation

Use a resource-bounded Prometheus plus Alertmanager and a small Grafana instance outside critical application workers if measured budget permits; compare a hosted collector/metrics service against retention/egress/residency costs. Start with gateway latency/error, service saturation, DB WAL/archive/replication/backup freshness, broker queue age/DLQ/confirm failures and oldest unacknowledged outbox/audit/privacy/financial obligation. Avoid high-cardinality user/resource labels and raw payload logging. Bound scrape/cardinality/retention by measured budget; owner decides host or hosted spend. Configure alerts with an actual reachable responder and test delivery; a dashboard alone is not assurance.

## Recovery and secrets

DEC-P2-07 targets: RPO15 minutes, RTO4 hours, daily encrypted backups + continuous WAL, backup30 days, monthly restore verification; rotation90 days where supported and immediately after suspected compromise. The derived policy file is canonical for numeric inputs. Inventory systems that cannot rotate on that schedule and require an explicit exception with expiry/owner.

Restore acceptance plan: isolated environment, retrieve independently stored keys/backups, replay WAL to declared recovery point, verify all service schema/role/TLS/constraint checks, reconcile Finance append-only chain and source inbox, replay restore-safe deletion/legal holds from authoritative records, recover unresolved outbox/audit obligations, verify inventory/ticket uniqueness and session revocation, measure data-loss interval and full customer-flow recovery time. Do not restore into staging/production or run a rollback drill without separate authorization. No recovery measurement is claimed.

RabbitMQ retry/DLQ recovery is canonical in the event catalogue: maximum 10 retries, exponential jitter, proposed 14-day DLQ copies, original IDs/digests and persistent PostgreSQL obligations. A terminal auth/schema/integrity error is quarantined, not retried10 times. No DLQ expiry may erase an unresolved financial/audit/privacy obligation. Administrator replay requires MFA, one-use step-up, current resource authorization and audit of reason/outcome. Backoff base/cap and alert latency thresholds remain explicit policy choices for the technical review, not undocumented constants.

Primary technical references checked30 November 2026: [Docker manager/quorum administration](https://docs.docker.com/engine/swarm/admin_guide/), [RDS Multi-AZ options](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZ.html), [RabbitMQ quorum queues](https://www.rabbitmq.com/docs/quorum-queues), [Prometheus label/cardinality guidance](https://prometheus.io/docs/practices/naming/). The proposed topology/monitoring choice is engineering judgment based on these mechanisms, not a supplier availability or cost commitment. Exact deployed versions and supported migration behavior must be checked by the separately authorized implementation session.

## Production mTLS preparation — DEC-P2-17 section 6 (30 November 2026)

The owner approved the existing security architecture and asked for production mTLS to be prepared as **defence in depth**. It is added to, and does not replace, the retained controls: per-peer HMAC with audience and replay protection, TLS certificate verification, private service networks, Gateway-only public ingress, centralized Identity step-up, privileged MFA, object authorization and financial separation of duties. Preparation only. Nothing is deployed, and no certificate lifetime, CA product or cost is chosen here.

| Step | Design | Exit evidence (later gate) |
| --- | --- | --- |
| 1 Private CA | Offline root; an online intermediate used only for issuing workload certificates; key custody and two-person access recorded with production account custody (section 7 choice) | Custody record; CA key never on a workload host |
| 2 Workload identity | One certificate per service and process role, with the service name as a URI SAN (for example `spiffe://kolovibe/prod/finance-api`); delivered as Swarm secrets; short lifetime with automatic renewal (lifetime to be selected and measured) | Issuance and renewal test; expiry alert fires before expiry |
| 3 Allowlist | Each server accepts only the peer SANs in the existing per-peer HMAC caller map, so mTLS and HMAC use one source of truth | Wrong-SAN and unknown-CA connections refused |
| 4 Rollout | Staging first: *permissive* (log peer identity, still accept) for one release, then *enforce*; production enforces from its first release | Logged peer identities match the caller map with zero unknown peers before enforcing |
| 5 Rotation and revocation | Trust bundle holds old and new intermediates during rotation; a compromised workload certificate is revoked by removing its SAN from the allowlist and re-issuing | Rotation drill and a revoked-peer refusal test (requires its own authorization) |

The RabbitMQ and PostgreSQL client connections already use TLS with certificate verification. Client certificates on those links follow the same CA in step 1.

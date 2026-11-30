# Production AWS architecture — proposal for owner approval (DEC-P2-17 section 7)

> **SUPERSEDED for production selection by DEC-P2-19 (30 November 2026).** AWS production is not approved. This proposal and its original prices/assumptions are preserved as historical architecture research and a possible future HA reference. The active design candidate is [OCI versus OVHcloud](PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md); existing AWS staging remains unchanged.

**Status: PROPOSED, 30 November 2026.** Design and research only. Nothing has been purchased, created, resized, deployed or reconfigured. Staging (two VMs in us-east-1a) is unchanged and stays as it is. This document answers the owner's section 7 instruction of 30 November 2026 at 09:18 UTC. It keeps DEC-P2-01 to DEC-P2-18 and does not ask for any decision already granted. It is not a technical, security, legal or supplier review signature. Every choice that depends on a workload measurement, a legal confirmation, a supplier quotation or a production budget is marked **BLOCKED** and stays blocked until that evidence exists.

Evidence for this document:

- [AWS price list extract](../evidence/phase2-2026-11-30-production-infra/aws_price_list_extract.json): AWS Price List Bulk API, retrieved 30 November 2026. The EC2 offer was published 24 November 2026 (version 20261124231417). The other offers carry their own version lines in the file.
- [Cost model](../../scripts/phase2_production_cost_model.py) and [its output](../evidence/phase2-2026-11-30-production-infra/cost_model_output.json).
- [Region latency probe](../../scripts/phase2_region_latency_probe.py), which the owner runs from Liberia. Nothing has been measured from Liberia yet.
- Dated web sources, listed in [section 14](#14-sources).

## Summary for the owner

| Question | Answer | State |
| --- | --- | --- |
| Region | **eu-west-1 (Ireland)** is the provisional recommendation. Alternatives are eu-west-3 (Paris) and af-south-1 (Cape Town). us-east-1 is cheapest, but whether its latency from Liberia is acceptable is unmeasured | **BLOCKED**: latency from Liberia (probe), legal residency review (#136) and owner budget |
| Orchestration | Keep Docker Swarm. No objective evidence requires another orchestrator | Recommendation |
| Swarm | 3 managers in 3 AZs (quorum survives one loss) and 3 workers in 3 AZs sized for N-1 with 25% headroom | Sizing **BLOCKED** on #274 measurements |
| PostgreSQL | **Option A, Amazon RDS for PostgreSQL Multi-AZ with PITR.** Option B (self-managed Patroni) costs about $98 a month less in AWS charges but moves failover, fencing, patching and upgrades onto KoloVibe staff | Owner choice; recommendation A |
| RabbitMQ | 3-node cluster, one node per AZ on the manager hosts; quorum queues; publisher confirms; PostgreSQL outbox stays authoritative | Recommendation |
| Ingress | Cloudflare (Pro) → cloudflared replica and host Nginx on each of the 3 managers; no inbound ports open | Recommendation |
| Monthly cost, recommended (eu-west-1, Option A) | AWS on demand **$1,452.13**; plus AWS Business Support+ $130.69, Cloudflare Pro $25.00 and R2 $47.25, for **$1,655.07**. With 1-year no-upfront reserved EC2 the total is **$1,352.45** | List prices for the stated assumptions. Staff, on-call, alert delivery, GuardDuty and security testing are **not included** and need quotes |
| Approval | Nothing proceeds to purchase until the owner approves a region, an option and a cost ceiling (section 12) | Awaiting owner |

## 1. Recommended region and alternatives

### Evidence by criterion

| Criterion | af-south-1 Cape Town | eu-west-1 Ireland | eu-west-3 Paris | eu-central-1 Frankfurt | us-east-1 N. Virginia |
| --- | --- | --- | --- | --- | --- |
| Availability Zones (AWS AZ page) | 3 | 3 | 3 | 3 | 6 |
| Account opt-in required | **Yes** (opt-in region, must be enabled) | No | No | No | No |
| Instance types needed (price list) | m7i, m6i, c7i, m7g present; **no r7i, no m7i-flex** | All present | All present | All present | All present |
| RDS PostgreSQL Multi-AZ db.m8g.large ($/h) | 0.444 | 0.372 | 0.390 | 0.400 | 0.336 |
| RDS db.m7g / db.r7g PostgreSQL offered | **Not in the price list** | Yes | Yes | Yes | Yes |
| m7i.large on demand ($/h) | 0.13335 | 0.11235 | 0.11760 | 0.12075 | 0.10080 |
| gp3 storage ($/GB-month) | 0.1047 | 0.088 | 0.0928 | 0.0952 | 0.080 |
| Internet egress, first 10 TB ($/GB) | **0.154** | 0.090 | 0.090 | 0.090 | 0.090 |
| Inter-region egress to the backup region ($/GB) | **0.147** | 0.02 | 0.02 | 0.02 | 0.02 |
| Amazon MQ for RabbitMQ offered (3-node) | Yes | Yes | Yes | Yes | Yes |
| Option A AWS monthly total (on demand) | **$1,785.61** (+23.0%) | **$1,452.13** (baseline) | $1,514.18 (+4.3%) | $1,552.99 (+6.9%) | $1,324.71 (−8.8%) |
| Latency from Liberia | **Unmeasured** | **Unmeasured** | **Unmeasured** | **Unmeasured** | **Unmeasured** |
| Residency and legal suitability | **Legal review required (#136)** | Same | Same | Same | Same |

Percentages compare each region's Option A on-demand AWS total with eu-west-1.

### Connectivity facts, and why proximity is not assumed

- ACE (Africa Coast to Europe) lands in Monrovia. Its European landings are Penmarch (France) and Carcavelos (Portugal), and it entered service on 15 December 2012 (Wikipedia, ACE cable system).
- DCD reported that ACE was then "the country's only source of international Internet bandwidth" and described outages caused by construction at the landing site. In May 2025 Orange Liberia celebrated a rerouted ACE link, and a new Monrovia–Lugato fibre "connects Liberia to six other undersea cables via Côte d'Ivoire" (AllAfrica). During a later four-day ACE outage, traffic was reported as maintained over that path.
- Cloudflare announced a Monrovia location on 13 September 2021. With Cloudflare in front, users in Liberia first reach Cloudflare locally, and the origin leg then runs from Cloudflare to the AWS region.
- Liberia's documented submarine paths run north to Europe or east along the West African coast. Cape Town is geographically on the same continent, but no documented direct path from Liberia to Cape Town was found. Whether traffic to Cape Town is routed via Europe, or along the coast, is unknown. **The closest region is therefore not assumed to be the fastest.** The probe measures this.

### Recommendation

1. **Provisional primary: eu-west-1 (Ireland).** It is the cheapest of the European candidates, offers every instance and database class in this design, has 3 AZs, needs no opt-in, and sits on the documented Europe-bound route from Liberia. The backup region is eu-central-1 (Frankfurt), keeping both copies inside the EU pending legal advice.
2. **Alternative 1: eu-west-3 (Paris).** It costs 4.3% more and is near the ACE Penmarch landing. Choose it if the probe shows a material latency advantage.
3. **Alternative 2: af-south-1 (Cape Town).** It costs 23.0% more, its egress is 71% dearer, it needs opt-in and it has fewer instance classes. Choose it only if legal review requires African residency or the probe shows it to be clearly faster.
4. **us-east-1** is 8.8% cheaper than eu-west-1 and is where staging runs. It stays a candidate only if the probe shows acceptable latency and legal review accepts US processing.

**BLOCKED until:** (a) the owner runs the probe from Liberia on at least two networks (for example Orange and Lonestar MTN, mobile and fixed), (b) legal review (#136) confirms whether any residency rule applies, and (c) the owner sets a budget. Section 7 below covers the legal position.

## 2. Architecture and network diagrams

### Logical architecture

```mermaid
flowchart TB
  U[Flutter apps and privileged web console users in Liberia]
  CF[Cloudflare edge, Monrovia and other locations<br/>Pro plan: WAF, TLS, DNS]
  R2[(Cloudflare R2<br/>private media and derivatives)]
  subgraph AWS[AWS production account, primary region]
    subgraph AZa[AZ a]
      M1[Manager 1<br/>cloudflared + host Nginx<br/>Swarm manager + RabbitMQ node 1]
      W1[Worker 1]
      DBP[(RDS primary)]
    end
    subgraph AZb[AZ b]
      M2[Manager 2<br/>cloudflared + host Nginx<br/>Swarm manager + RabbitMQ node 2]
      W2[Worker 2]
      DBS[(RDS synchronous standby)]
    end
    subgraph AZc[AZ c]
      M3[Manager 3<br/>cloudflared + host Nginx<br/>Swarm manager + RabbitMQ node 3]
      W3[Worker 3]
      MON[Monitoring node]
    end
  end
  BK[(Backup account, second region<br/>independent encrypted copies)]
  U --> CF
  CF -- outbound-only tunnel replicas --> M1 & M2 & M3
  M1 & M2 & M3 --> GW[Gateway service, Swarm overlay]
  GW --> SVC[12 owning services, 2 replicas each, spread across W1 to W3]
  SVC --> DBP
  DBP -. synchronous replication .-> DBS
  SVC --> MQ[RabbitMQ quorum queues]
  SVC --> R2
  DBP -. automated backups and snapshot copies .-> BK
```

### Network

```mermaid
flowchart LR
  subgraph VPC[Production VPC, one /16, three AZs]
    subgraph PUB[Public subnets x3]
      MGR[Managers: public IPv4, security group allows no inbound]
      NAT[NAT gateway per AZ]
    end
    subgraph APP[Private app subnets x3]
      WRK[Workers]
      MONI[Monitoring]
    end
    subgraph DATA[Private data subnets x3]
      RDS[(RDS subnet group)]
    end
    S3E[S3 gateway endpoint]
  end
  CFN[Cloudflare] <-. tunnel opened outbound from managers .- MGR
  WRK --> NAT --> INET[Internet: R2, registry, OS updates]
  WRK --> S3E
  MGR <--> WRK
  WRK --> RDS
```

| Flow | Allowed | Control |
| --- | --- | --- |
| Internet → any instance | **None.** No inbound rule on any security group | Security groups, no load balancer, no SSH |
| Managers → Cloudflare | Outbound 443 and 7844 only | cloudflared outbound tunnel |
| Nginx → Gateway | Swarm overlay, encrypted overlay network option, HMAC and verified TLS retained | ADR-014, DEC-P2-06 |
| Swarm control plane | 2377/tcp, 7946/tcp+udp and 4789/udp only between node security groups | Security group references |
| Services → RDS | 5432 from the worker security group only; TLS with certificate verification | RDS security group, per-service roles |
| Services → RabbitMQ | 5671 (TLS) from the worker security group only | Per-producer and per-consumer credentials |
| Administration | AWS Systems Manager Session Manager; no port 22 | IAM, MFA and session logs |

## 3. Production Docker Swarm topology and failure domains

**Docker Swarm is retained.** The approved stack, the reviewed deployment tooling and the operating skills all assume Swarm. Kubernetes would add a control plane, new manifests and new failure modes, and no requirement in DOC-205, the event catalogue or the policy file needs a capability Swarm lacks. A different orchestrator would need objective evidence (for example, autoscaling requirements Swarm cannot meet at measured load), and none exists.

| Role | Count | Type (assumption) | Placement | Failure tolerance |
| --- | --- | --- | --- | --- |
| Managers | 3 | m7i.large (2 vCPU, 8 GiB) | one per AZ | Raft quorum of 2 of 3 survives the loss of one manager or one AZ (Docker manager administration guide) |
| Workers | 3 | m7i.xlarge (4 vCPU, 16 GiB) | one per AZ | Remaining 2 workers carry peak load at ≤75% CPU and memory |
| Monitoring | 1 | m7i.large | AZ c | Monitoring loss does not stop the service; an external probe alerts on it |

- Managers run only Nginx, cloudflared, the RabbitMQ node, node exporters and the Swarm control plane. Application services are constrained to workers (`node.role == worker`).
- Every stateless service runs **2 replicas** with `placement.preferences: spread=node.labels.az`, so no single AZ holds both. Media workers scale separately with bounded CPU and memory (DEC-P2-17 section 5 limits).
- Rolling updates use `update_config.order: start-first`, `failure_action: rollback` and health checks. The 25% headroom must also hold during an update and a migration job.
- The Raft state is backed up daily from a manager (encrypted, to the backup account), so a loss of quorum can be recovered by `--force-new-cluster` from a surviving manager.

## 4. PostgreSQL high availability and backup

### Option A, Amazon RDS for PostgreSQL Multi-AZ (recommended)

- One primary and one standby in another AZ. AWS documents failover times as "typically 60–120 seconds". The DNS endpoint moves to the standby, so services reconnect without a configuration change.
- Automated backups with 30-day retention (DEC-P2-07) and point-in-time recovery. Automated backups are also replicated to the backup region.
- A daily encrypted logical export of each service database is written to the separate backup account. It supports per-service restore and re-applying the erasure ledger (DEC-P2-18).
- Per-service databases and roles as today; TLS with `verify-full`; no cross-service access.
- AWS performs storage, replication, patching windows and failover. KoloVibe still owns schema migrations, role design, parameter review and restore tests.

### Option B, self-managed PostgreSQL with Patroni

- Two PostgreSQL nodes (m7i.large, 200 GB gp3 each) in two AZs, with Patroni in synchronous mode and etcd as the consensus store (3 members on the 3 managers).
- pgBackRest: weekly full, daily differential and continuous WAL archiving to S3, replicated to the backup account.
- KoloVibe owns fencing, split-brain prevention, failover testing, minor and major upgrades, OS patching, disk growth and monitoring.

### Comparison

| Factor | A: RDS Multi-AZ | B: Patroni on EC2 |
| --- | --- | --- |
| AWS cost, eu-west-1, on demand | Database lines $306.46 | Database lines $208.43 (about $98 a month less) |
| Routine failover | Managed; documented typical 60–120 s | Patroni-managed; must be measured |
| Data loss on AZ failure | Synchronous standby | Synchronous mode, if configured and kept healthy |
| PITR | Built in, 30 days | pgBackRest, operator-run |
| Staff skills and hours | Lower | Higher: on-call DBA-level skills required |
| Risk of an operator error during failover | Lower | Higher |
| Portability | Lower | Higher |

**Recommendation: Option A.** The saving from B is smaller than any credible cost of the extra operating work, and B's failure modes (fencing, split brain) are the hardest to get right. If the owner prefers B for cost, it must not go live until a failover drill and a restore have passed.

## 5. RabbitMQ high availability and recovery

- Three RabbitMQ nodes, each a separate Swarm service pinned to one manager (one per AZ), with persistent EBS volumes. TLS on 5671; separate users per producer and consumer (INF-07).
- All business queues are **quorum queues** (replication factor 3, survives one node loss). Publishers use confirms; consumers acknowledge only after their PostgreSQL commit (inbox). PostgreSQL outbox and inbox tables stay authoritative. Retry and dead-letter rules are those in the event catalogue (maximum 10 retries, DLQ, DEC-P2-08).
- Definitions (users, vhosts, policies, queues) are exported daily to the backup account.
- **Recovery.** Loss of one node: queues continue; rebuild the node and rejoin it. Loss of the whole broker: recreate it from definitions, then the outbox re-publishes everything not yet confirmed. Consumers are idempotent, so duplicates are safe.
- **Amazon MQ for RabbitMQ** (managed 3-node mq.m7g.large) costs $667.66 a month in eu-west-1. The self-run cluster adds nothing to the manager hosts' cost. Managed would remove broker patching, at roughly 46% of the whole AWS bill. It is not recommended at this stage.

## 6. Ingress, DNS, Cloudflare and TLS

- **Cloudflare Pro** ($25 a month billed monthly, $20 billed annually): proxied DNS, managed WAF rules, TLS at the edge. Business ($250 or $200) is needed only if a contractual uptime SLA from Cloudflare is required.
- **Cloudflare Tunnel replicas.** cloudflared runs on all three managers against one tunnel. Cloudflare documents that each replica opens four connections and that "if a single host running cloudflared goes down, the remaining replicas continue to serve traffic". It also documents that replicas are **not health-checked**: requests go to the nearest replica, and Cloudflare retries other replicas after a failure without guaranteeing which. **Design correction:** a local watchdog on each manager stops cloudflared whenever the local Nginx or Gateway health check fails, so an unhealthy host leaves the tunnel. Health-based steering would need Cloudflare Load Balancing with one tunnel per AZ. Its price was not verified in this review, so it is an alternative to quote, not part of the cost.
- **Origin protection.** No inbound ports exist, so the origin cannot be reached except through the tunnel. Nginx overwrites forwarded headers and trusts only the tunnel (INF-03).
- **TLS.** Edge certificates are managed by Cloudflare. Origin-side traffic stays on the encrypted tunnel; internal hops use verified TLS; production mTLS follows the plan in the [production assessment](PHASE-02_Production_and_Security_Assessment.md#production-mtls-preparation--dec-p2-17-section-6-30-november-2026).
- **DNS (INF-08).** The domain must be registered and held in an organization-controlled registrar and Cloudflare account, with registrar lock, MFA, two named administrators and separate staging and production records. **BLOCKED**: the owner must confirm which domain is production and who holds the account.

## 7. Security and identity architecture

| Area | Design |
| --- | --- |
| Accounts | AWS Organizations: management (billing only), production, staging (existing), backup and log archive (restricted), security tooling. Cloudflare, registrar and registry accounts belong to the organization, not a person |
| Human access | IAM Identity Center with MFA for every user; root user locked with a hardware MFA and used only for break-glass; two named administrators |
| Guardrails | Service control policies: deny regions other than the two approved, deny disabling CloudTrail or GuardDuty, deny deleting backup vaults or the log archive |
| Workload access | Instance roles with least privilege; IMDSv2 required; no long-lived access keys; CI deploys through GitHub OIDC with a protected environment and approval (INF-12) |
| Encryption | EBS, RDS, S3 and backups encrypted with KMS customer-managed keys; the backup account's keys are separate from production's |
| Secrets | Swarm secrets as today. Rotation every 90 days where supported and at once after suspected compromise (DEC-P2-07); exceptions listed with an owner and an expiry |
| Detection | CloudTrail (organization trail to the log archive), GuardDuty, VPC flow logs and AWS Config, with alerts to the incident channel |
| Data protection | Restore-safe deletion: the erasure ledger is re-applied before any restored system serves traffic (DEC-P2-18) |
| Legal | Liberian law status is **conflicting in the sources**. A news report of 21 August 2026 says the President signed a Data Protection Act. A legal research page updated 23 October 2026 still lists the law as a bill with no regulator. No source found states a localisation or cross-border transfer rule. **No legal conclusion is drawn.** Legal review (#136) must confirm the Act's status, transfer rules, the role of the ECOWAS framework and the processor terms before the region is fixed |

## 8. Capacity assumptions and scaling thresholds

**Every number here is an engineering assumption, to be replaced by #274 measurements before purchase.**

| Assumption | Value used | Basis |
| --- | --- | --- |
| Staging baseline | about 1.3 GiB total container memory for 8 services and jobs, CPU near idle | One sample, 27 November 2026 inspection |
| Production services | 12 services × 2 replicas, web console, jobs and media workers | Approved architecture |
| Internet egress from AWS | 800 GB a month (300 GB API and web, 500 GB media derivatives to R2) | Assumption |
| NAT processing | 550 GB a month | Assumption |
| Inter-AZ traffic | 500 GB each way a month | Assumption |
| R2 | 1 TB stored; 5 million Class A and 50 million Class B operations a month | Assumption |
| Database | 100 GB storage, 100 GB backup beyond the free allocation | Assumption |
| Users | **Unknown.** No expected peak user count or request rate has been supplied | **BLOCKED** |

| Signal | Proposed threshold (to confirm after measurement) | Action |
| --- | --- | --- |
| Worker CPU, p95 over 7 days | > 60% with all nodes up (so N-1 stays ≤ 75%) | Add a worker or move up one size |
| Worker memory reservations | > 75% of N-1 capacity | Add a worker |
| RDS CPU p95 or freeable memory | > 60% CPU, or < 25% memory free | Move up one instance class |
| RDS connections | > 70% of the configured maximum | Review pooling before resizing |
| Disk use | > 70% on any volume | Grow the volume |
| RabbitMQ | oldest message age above the per-queue SLO, or any DLQ message | Scale consumers or investigate |

## 9. Monitoring, alerting and incident response

| Monitored | Examples |
| --- | --- |
| Availability and latency | External synthetic checks through Cloudflare; Gateway request rate, error rate and p95/p99 latency per route group |
| Saturation | Node CPU, memory, disk and network; container restarts and OOM kills |
| PostgreSQL | Replication state, failover events, WAL and backup freshness, latest restorable time, connections, storage |
| RabbitMQ | Queue depth and oldest message age, unacknowledged messages, DLQ count, confirm failures, quorum member health |
| Obligations | Oldest unprocessed outbox, audit delivery lag, privacy erasure ledger lag, financial obligations, failed background jobs |
| Security | GuardDuty findings, root sign-in, IAM changes, CloudTrail tampering |

- Stack: Prometheus, Alertmanager, Grafana and Loki on the monitoring node, with bounded retention and no user-level labels. An external check from outside AWS alerts if monitoring itself goes down.
- **BLOCKED**: the owner must name at least two incident responders and choose an alert delivery channel. Alert delivery must be tested end to end and acknowledged before go-live.
- Runbooks to write before go-live: incident response, RDS failover, AZ loss, manager quorum loss, RabbitMQ rebuild, region disaster recovery, secret and certificate rotation, restore test.

## 10. RPO, RTO and disaster recovery

**Routine high availability and disaster recovery are different things.** 99.9% monthly availability allows about 43.8 minutes of downtime a month. A four-hour disaster recovery would use that budget more than five times over, so the 4-hour RTO is **not** evidence for 99.9%. The 99.9% target rests only on routine HA:

| Event | Mechanism | Expected effect | Verification |
| --- | --- | --- | --- |
| One worker fails | Swarm reschedules; second replica in another AZ serves | Seconds of errors at most | Node-drain test |
| One manager or AZ fails | Raft quorum 2 of 3; tunnel replicas; RabbitMQ quorum | Brief retries | AZ-loss game day |
| RDS primary fails | Multi-AZ failover (typical 60–120 s documented) | 1–2 minutes of write errors | Forced failover test |
| RabbitMQ node fails | Quorum queues continue on 2 of 3 | None expected | Node-kill test |

Disaster recovery (region loss or data corruption):

| Target (DEC-P2-07) | Mechanism | Verification |
| --- | --- | --- |
| RPO 15 minutes | RDS PITR and cross-region automated backup replication; daily logical exports; RabbitMQ re-driven from the outbox | Restore test measures the actual data-loss interval |
| RTO 4 hours | Infrastructure as code rebuilds the VPC and Swarm in the backup region; database restored from replicated backups; DNS moved in Cloudflare | Timed, authorized drill |
| Daily encrypted backups, continuous WAL | RDS automated backups (or pgBackRest in B) | Backup-freshness alert |
| 30-day retention, subject to legal review | RDS retention 30 days; backup account lifecycle rules | Configuration review |
| Monthly restore verification | Restore into an isolated account, run schema, role, TLS and Finance chain checks, re-apply the erasure ledger | Monthly evidence record |

No recovery measurement is claimed here. Each row needs its own authorized test.

## 11. Itemized monthly cost comparison

All prices are AWS list prices from the 30 November 2026 retrieval, in USD, excluding tax, credits and discounts, for 730 hours a month. "Reserved" means 1-year no-upfront standard reserved instances for EC2. RDS is priced on demand in both columns.

### Recommended: eu-west-1, Option A (RDS)

| Line | Quantity and basis | Monthly USD |
| --- | --- | --- |
| Swarm managers | 3 × m7i.large at $0.11235/h | 246.05 |
| Manager EBS | 3 × 60 GB gp3 at $0.088 | 15.84 |
| Swarm workers | 3 × m7i.xlarge at $0.2247/h | 492.09 |
| Worker EBS | 3 × 100 GB gp3 | 26.40 |
| Monitoring node | 1 × m7i.large | 82.02 |
| Monitoring EBS | 200 GB gp3 | 17.60 |
| RDS PostgreSQL Multi-AZ | db.m8g.large (2 vCPU, 8 GiB, Graviton4) at $0.372/h | 271.56 |
| RDS storage | 100 GB Multi-AZ gp3 at $0.254 | 25.40 |
| RDS backup beyond free allocation | 100 GB at $0.095 | 9.50 |
| NAT gateways | 3 × $0.048/h | 105.12 |
| NAT data processed | 550 GB at $0.048 | 26.40 |
| Public IPv4 | 6 × $0.005/h | 21.90 |
| EBS snapshots | 300 GB at $0.05 | 15.00 |
| Internet egress | 700 GB billable (first 100 GB free) at $0.09 | 63.00 |
| Inter-AZ transfer | 500 GB each way at $0.01 | 10.00 |
| Cross-region backup copy | 300 GB at $0.02 | 6.00 |
| Backup copy in eu-central-1 | 500 GB S3 Standard at $0.0245 | 12.25 |
| KMS keys | 6 × $1 | 6.00 |
| **AWS subtotal** | | **1,452.13** |
| AWS Business Support+ | greater of $29 or 9% of AWS charges | 130.69 |
| Cloudflare Pro | billed monthly | 25.00 |
| Cloudflare R2 | 990 GB × $0.015 + 4 M Class A × $4.50 + 40 M Class B × $0.36 (after free tier) | 47.25 |
| **Total, on demand** | | **1,655.07** |
| **Total with 1-year reserved EC2** | AWS $1,174.50 + support $105.70 + Cloudflare + R2 | **1,352.45** |

### All regions and both options (totals including support, Cloudflare Pro and R2)

| Region | A on demand | A reserved EC2 | B on demand | B reserved EC2 |
| --- | --- | --- | --- | --- |
| af-south-1 | 2,018.56 | 1,625.96 | 1,889.85 | 1,418.72 |
| eu-west-1 | **1,655.07** | **1,352.45** | 1,548.22 | 1,185.09 |
| eu-west-3 | 1,722.71 | 1,404.11 | 1,610.57 | 1,228.25 |
| eu-central-1 | 1,765.01 | 1,439.79 | 1,649.98 | 1,259.72 |
| us-east-1 | 1,516.18 | 1,244.71 | 1,418.73 | 1,092.95 |

### Not included: quote or measurement required

| Item | Why it is not priced |
| --- | --- |
| Staff, on-call and DBA time | Needs a supplier or staffing quote. Option B needs more of it |
| Alert delivery service (paging or SMS) | Owner has not chosen a channel |
| GuardDuty, AWS Config, VPC flow log storage, CloudWatch | Usage-based; measure during the 30-day GuardDuty trial, then quote |
| Cloudflare Load Balancing (health-steered alternative) | Price not verified in this review |
| Penetration test and independent security review | Supplier quote |
| Independent accounting review (DR-FIN-04) | Supplier quote |
| Domain registration | Existing owner cost |
| Reserved RDS pricing | Not extracted; would lower Option A further |

## 12. Risks, trade-offs and owner approvals

| Risk or trade-off | Effect | Mitigation |
| --- | --- | --- |
| Region chosen before latency is measured | Slower app for users in Liberia | Probe from Liberia first (BLOCKED) |
| Liberian data protection law status unclear | Possible residency or transfer rule | Legal review (#136) before fixing the region |
| Liberia's international links are few | Outages outside KoloVibe's control | Out of scope; the app must handle offline and retry states |
| RabbitMQ on manager hosts | Broker load could starve the control plane | Resource reservations on managers; move to dedicated nodes if measured load requires |
| Single monitoring node | Monitoring blind spot | External check on monitoring itself |
| Tunnel replicas without health checks | Requests could reach an unhealthy host | Watchdog stops cloudflared on failure; Load Balancing as a quoted alternative |
| Assumed workload | Costs could be wrong in either direction | #274 measurements before purchase |
| Option B chosen | Higher operating risk | Failover drill and restore must pass first |

**Owner approvals required (none are requested for decisions already granted):**

1. Primary and backup region, after the probe and legal review.
2. Option A (RDS) or Option B (Patroni).
3. A monthly cost ceiling, and whether to buy 1-year reservations after the first measured month.
4. The production domain, plus the named holders of the AWS, Cloudflare, registrar and registry accounts.
5. At least two named incident responders and an alert channel.
6. Authorization for each implementation phase below. No phase starts without it.

## 13. Implementation phases, acceptance gates and rollback

None of these phases is authorized. Each needs its own owner approval.

| Phase | Work | Acceptance gate | Rollback |
| --- | --- | --- | --- |
| P0 Accounts | Create the organization, accounts, Identity Center, MFA and SCPs; enable the region (opt-in if af-south-1) | Two named admins sign in with MFA; root locked; SCPs tested | Close the new accounts; no workload yet |
| P1 Network | VPC, subnets, NAT, endpoints and security groups as code | Infrastructure-as-code plan reviewed; no inbound rule exists | Destroy the stack |
| P2 Data | RDS (or Patroni), KMS, backup account, replication | Forced failover test; restore into an isolated account; erasure ledger re-applied | Delete the instance; nothing serves traffic yet |
| P3 Platform | Swarm managers and workers, RabbitMQ, Nginx, cloudflared, registry access | Node-loss, AZ-loss and broker node-loss tests; capacity at measured peak with 25% headroom | Remove the stack; DNS unchanged |
| P4 Operations | Monitoring, alerts, runbooks, responders | Synthetic incident delivered and acknowledged; restore drill within RPO and RTO | Not applicable |
| P5 Security | mTLS rollout, penetration test, review of the 49 STRIDE rows | No unresolved critical or high finding | Fix before go-live |
| P6 Cutover | Data migration (if any), DNS change in Cloudflare | Owner go decision; smoke tests pass | Revert DNS in Cloudflare to the previous target |

## 14. Sources

Retrieved 30 November 2026 unless a date is given.

- AWS Price List Bulk API, offers AmazonEC2 (published 2026-11-24T23:14:17Z), AmazonRDS, AWSDataTransfer, AmazonS3, AmazonVPC, AmazonMQ and awskms. Extract: [aws_price_list_extract.json](../evidence/phase2-2026-11-30-production-infra/aws_price_list_extract.json).
- AWS, [Now Open – AWS Africa (Cape Town) Region](https://aws.amazon.com/blogs/aws/now-open-aws-africa-cape-town-region/) (22 April 2020): three Availability Zones.
- AWS, [Availability Zones](https://docs.aws.amazon.com/de_de/global-infrastructure/latest/regions/aws-availability-zones.html): AZ IDs per region.
- AWS, [Enable or disable AWS Regions](https://docs.aws.amazon.com/accounts/latest/reference/manage-acct-regions.html): af-south-1 is an opt-in region.
- AWS, [Failing over a Multi-AZ DB instance](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZ.Failover.html): "typically 60–120 seconds".
- AWS, [Support pricing](https://aws.amazon.com/premiumsupport/pricing/): Business Support+ $29 minimum or 9% of the first $10K.
- Cloudflare, [R2 pricing](https://developers.cloudflare.com/r2/pricing/), [plans](https://www.cloudflare.com/plans/), [tunnel availability](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/configure-tunnels/tunnel-availability/), and the [13 September 2021 network press release](https://www.cloudflare.com/press/press-releases/2021/cloudflare-grows-its-network-to-speed-up-and-secure-the-internet/) listing Monrovia.
- [ACE (cable system)](https://en.wikipedia.org/wiki/ACE_(cable_system)); [DCD on the ACE landing station](https://datacenterdynamics.com/en/news/liberia-to-move-ace-cable-landing-station-after-construction-causes-outages); [AllAfrica on the ACE rerouting](https://allafrica.com/stories/202505070423.html) (event of 2 May, published May 2025).
- [Liberian Investigator, 21 August 2026](https://liberianinvestigator.com/boakai-signs-cybercrime-data-protection-acts/) and [Law Lab Africa, Liberia, updated 23 October 2026](https://research.lawlab.africa/liberia/): conflicting reports on the data protection law.
- Docker, [Swarm administration guide](https://docs.docker.com/engine/swarm/admin_guide/); RabbitMQ, [quorum queues](https://www.rabbitmq.com/docs/quorum-queues), as already cited in the production assessment.

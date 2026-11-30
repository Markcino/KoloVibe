# Production architecture: OCI versus OVHcloud

30 November 2026. **Canonical production design candidate; provider/Option B preference CONDITIONALLY ACCEPTED under DEC-P2-20; complete design/funding NOT ACCEPTED.** [DEC-P2-20](../governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-20--production-budget-clarification-and-conditional-architecture-direction) sets the **production hosting/support ceiling at USD1,000/year**, approximately USD83.33/month. AWS staging is separately funded USD1,200/year, unchanged and visible in overall project exposure. This supersedes DEC-P2-19's total-project budget interpretation. [PR #340](https://github.com/Markcino/KoloVibe/pull/340) and its [AWS proposal](PHASE-02_Production_AWS_Architecture_PROPOSED.md) remain historical research; AWS production is not approved. No resources, DNS, payments or deployments were changed; Phase3 is unauthorized.

## 1. Recommendation and evidence boundary

**Owner-conditionally-accepted preference: OVHcloud Option B, three VPS-3; fallback: OCI paid compute in a native private VCN.** Each preferred host has6 vCPU,12GB RAM and approximately100GB NVMe; three schedulable managers, PostgreSQL primary/standby and three RabbitMQ quorum members retain all twelve owning services and approved security boundaries. Economy/Balanced remain alternatives. Conditional preference is not proof of stock, private transport, workload fit, independent failure domains, whole-application HA or affordability. OCI free capacity is optional saving only, never the fallback's availability baseline.

The staging-only budget conflict is **resolved**. Recalculated known first-year production sensitivity is **USD789.93**, leaving **USD210.07** at the ceiling before unpriced production expenses and their contingency; this is not an allowance to spend. Mandatory independent assurance/release costs and overall exposure remain visible separately. All three budget verdicts remain **BLOCKED**, with no claim of full funding or achieved SLOs.

Published facts and prices were checked on 30 November 2026 in the [source/evidence register](../evidence/phase2-2026-11-30-oci-ovh/README.md). OCI's public pricing API has supplier `lastUpdated` 2 November 2026; its current PDF is dated 1 November. The API extract retains SKU units and tiers. OVH advertises the **VPS 2027** range already; use that exact range name rather than older VPS 2026 plans. OVH prices below are **USD advertised “from” amounts, not verified no-commitment renewal quotes**. They are sensitivity inputs, not procurement prices. Public catalogue presence proves no stock, tenancy eligibility, payment acceptance or throughput.

Evidence inspected: current `main` at `5969f318` (merged #340), #139 and #274 including both #274 comments, existing Dockerfiles/CI/staging stack, approved decisions and phase report. #274's completed record has 101 samples/about 1.7 h instead of 24 h; its capacity snapshot shows 2000/2000m CPU reserved and 2304/3812 MiB reserved, **not** actual peak utilization. Eight deployed APIs do not measure the future twelve-service workload. No SSH was attempted; no AWS staging action was repeated.

## 2. Exact candidate plans and provider comparison

| OVH standard-region Linux plan | Advertised USD/month | vCores / RAM | Included NVMe system disk | Public port / traffic |
| --- | ---: | --- | --- | --- |
| VPS-2 2027 | 8.50 | 4 / 8 GB | 75 GB | 1 Gbit/s / unlimited under applicable terms |
| VPS-3 2027 | 12.32 | 6 / 12 GB | 100 GB | 2 Gbit/s / unlimited under applicable terms |
| VPS-4 2027 | 23.37 | 8 / 24 GB | 200 GB | 3 Gbit/s / unlimited under applicable terms |

Source: [OVH Worldwide VPS](https://www.ovhcloud.com/en/vps/). A dedicated IPv4, anti-DDoS and daily backup are advertised as included. Extra IPs, snapshots, advanced backups, regions and commitment choices can change the bill. Europe is evaluated; APAC quotas and Local Zone storage/features differ. These are shared virtual CPU resources, not measured dedicated-core performance. Provider backup copy/retention descriptions differ by option: do not treat the included previous-day restore point as independent DR or assume seven-day premium retention is free.

| Comparison | OVHcloud | OCI |
| --- | --- | --- |
| Two-node reference hosting/year | VPS-2 + VPS-4: **$382.44 indicative** | A1 paid 4 OCPU/8 GB + 8 OCPU/24 GB, 280 GB balanced disk: **$1,614.48 gross**; see section 3 |
| Three-node reference hosting/year | 3 × VPS-3: **$443.52 indicative** | 3 × A1 2 OCPU/8 GB, 300 GB disk: **$993.96 gross** before project extras |
| Capacity | No stock or host anti-affinity verified; same DC may share hosts/power | A1 capacity can be unavailable; paid upgrade does not guarantee A1 stock; region/AD/shape quotas apply |
| Storage and I/O | Local NVMe capacity included; fsync latency/IOPS and recovery unmeasured | Boot/block storage separately priced; 10 VPU balanced = $0.0425/GB-month; performance tied to volume/shape limits |
| Network and IP | Included primary IPv4/port; extra IP quote required; vRack on compatible Public Cloud/bare-metal, **not assumed on VPS** | Native VCN/subnets/NSGs; no AWS-style NAT hourly line assumed; 10,240 GB/month first egress tier free; excess EU $0.0085/GB, Africa $0.05/GB from API |
| Security | Anti-DDoS and optional edge rules supplement host firewall; operator secures OS/Swarm/data | IAM/NSGs/security lists and baseline DDoS available; paid WAF/network-firewall products are distinct and not silently added |
| Operations | Simpler fixed VPS bill, but DBA/broker/OS/on-call work is ours | More IAM/quota/billing complexity, private networking and flexible sizing; same self-managed application operations |
| Support and reliability | Standard support included; business-hours response objective is not a four-hour recovery guarantee | Always Free has no SLA or Oracle Support; paid support entitlement must be confirmed for the account; provider SLA is not application SLO |
| Recovery | Local snapshot is correlated with provider/DC/account; independent OCI encrypted copy proposed | Same-tenancy block snapshots are insufficient; independent OVH copy/quote required when OCI hosts production |
| Scaling/lock-in | VPS upgrade can require reboot; downgrade generally requires migration; standard Linux/SQL/images portable | Resize/recreate after capacity checks; A1 ARM image work required; avoid OCI-specific application/database dependencies |
| Billing | Quote must cover renewal, term, region, tax, setup, IP, backup and currency; historical March 2026 price increase is evidence against assuming fixed future rates | PAYG can exceed ceiling; budgets notify rather than stop spending; quotas constrain resources, not every charge |
| Liberia/payment | Mastercard listed generally; **Liberian customer, card issuer/BIN and account acceptance unverified** | Major-logo non-PIN debit/credit guidance; **Liberian country/card/account acceptance unverified** |

OVH Public Cloud is a networking-capable alternative, not the same VPS product: [current pricing](https://www.ovhcloud.com/en/public-cloud/prices/) shows d2-8 (4 vCore/8 GB/50 GB) at $0.0439/h. Two continuously billed nodes at 8,760 h are **$769.13/year before separately billed IPs, storage adjustments and every other project cost**. Public Cloud's October 2026 change unbundles IPv4 and B3 local storage; do not use old bundles or approximate monthly columns as hourly billing. B3 dedicated-resource plans need a region quote and exceed the low-end VPS economics. [Bare-metal catalogue](https://www.ovhcloud.com/en/bare-metal/prices/) and [Kimsufi](https://www.kimsufi.com/en-gb/) were evaluated: dedicated CPU/RAID may help FFmpeg/I/O, but no suitable region/stock/renewal/setup/private-network quote was verified. A single dedicated box remains one failure domain. No fabricated dedicated-server price is included.

## 3. OCI paid, free and mixed configurations

Exact OCI flexible shape candidates are **VM.Standard.A1.Flex** (Ampere), **VM.Standard.E4.Flex** (AMD) and **VM.Standard3.Flex** (Intel). Verified USD PAYG rates: A1 B93297 $0.01/OCPU-hour, memory B93298 $0.0015/GB-hour; AMD E4 B93113 $0.025/OCPU-hour, B93114 $0.0015/GB-hour; Intel X9 B94176 $0.04/OCPU-hour, B94177 $0.0015/GB-hour. **A1 1 OCPU = 1 vCPU; x86 1 OCPU = 2 vCPU**; equal vCPU counts do not establish equivalent application throughput. E5 is $0.03/OCPU-hour plus $0.002/GB-hour. Shape availability, per-core bandwidth and regional support require [shape](https://docs.oracle.com/en-us/iaas/Content/Compute/References/computeshapes.htm) validation. No preemptible capacity is proposed for DB/broker/control plane.

At 8,760 h/year and balanced boot+block storage charged gross at $0.0425/GB-month, without credits/free discounts:

| Configuration | Annual compute | Annual boot/block | Hosting subtotal | Consequence |
| --- | ---: | ---: | ---: | --- |
| Sustainable paid A1 fallback: 2 OCPU/8 GB manager + 2 OCPU/16 GB worker; 100 GB each | 665.76 | 102.00 | **767.76** | Only 4 ARM vCPU total; sizing NOT VALIDATED; little room for project extras |
| A1 original sizing targets: 4 OCPU/8 GB + 8 OCPU/24 GB; 80+200 GB | 1,471.68 | 142.80 | **1,614.48** | Exceeds entire $1,000 ceiling before extras |
| 3 paid A1 managers with workloads: 2 OCPU/8 GB/100 GB each | 840.96 | 153.00 | **993.96** | Hosting nearly exhausts ceiling; no claimed HA or spare-node capacity |
| AMD E4 original targets: 2+4 OCPU, 8+24 GB, 280 GB | 1,734.48 | 142.80 | **1,877.28** | x86 image fallback, financially outside ceiling |
| Intel X9 same original targets | 2,522.88 | 142.80 | **2,665.68** | More expensive x86 alternative; not recommended |

These include boot storage; there is no double-counted “free boot disk”. Native public IP charging was not verified against a current account tariff; the historical Oracle networking guide describes no charge, but current confirmation is required. Snapshot/object backup storage, requests, excess transfer, paid monitoring and taxes are additional. OCI Standard object storage B91628 is $0.0255/GB-month above its free tier; B91627 requests are $0.0034/10,000 above 50,000 monthly. Volume backup size/change rate must be quoted; object backup pricing is not a promise that every snapshot has the same rate.

**Free/mixed sensitivity (Option C):** the current [Always Free resource guide](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) says 1,500 A1 OCPU-hours and 9,000 GB-hours monthly for free tenancies (2 OCPU/12 GB equivalent), 200 GB total boot+block and two AMD E2.1.Micro at 1/8 OCPU/1 GB each. The paid-tenancy [price list](https://www.oracle.com/cloud/price-list/) and saved API retain 3,000/18,000 monthly A1 tiers. **Conflict is recorded, not resolved by choosing the larger number.** Even the larger historical allowance is below the original 12-vCPU targets. The micro shapes are unsuitable for the full stateful stack; do not count them as full x86 cores.

Illustratively split the small paid fallback into 1 OCPU/6 GB free and 3 OCPU/18 GB paid; gross charge for the paid portion alone is $499.32/year, plus up to $102/year disks if no storage entitlement can be relied on. Two free A1 OCPUs/12 GB with the other 2/12 paid would be $332.88/year compute, also conditional. These arithmetic sensitivities are not guaranteed allocations; **$767.76 is the saving-independent paid fallback** for that smaller topology. Paid AMD E4 at 2+2 vCPU/8+16 GB and 200 GB disk is $855.36/year if A1 or ARM compatibility fails, before extras. If neither fallback fits actual demand and full costs, OCI is not viable within the ceiling.

The guide explicitly warns about host-capacity errors and reclamation of idle free instances (seven-day CPU/network/memory criteria); FAQ also permits suspension of abandoned accounts after 30 days. No synthetic load to evade policies. Use only organization-authorized accounts, valid identity/billing, MFA/recovery contacts and independent backups; no duplicate free accounts, false billing location or assumed instant suspension recovery. Reclamation can stop production immediately; reacquisition, home-region choice and four-hour recovery are unproven. Paid capacity can also be unavailable. Account suspension requires provider support, while restoration to the other provider needs verified x86/ARM images, keys, legal approval and capacity; a fallback provider is **not a warm standby**.

## 4. Regions, Liberia connectivity and payment evidence

**Primary region candidate: OVH Gravelines (GRA, France); compare Strasbourg (SBG) and Roubaix (RBX). Fallback OCI candidate: eu-marseille-1; compare eu-paris-1, uk-london-1, eu-frankfurt-1 and af-johannesburg-1.** This is a test shortlist, not a measured latency ranking. France is a reasonable geographic candidate; routing from Liberia can reverse that preference. OCI Marseille/Paris/Johannesburg are single-AD regions; London/Frankfurt have three ADs in the published region table. Fault domains in one AD do not create independent datacentres. OVH GRA/SBG are not its Paris three-AZ product; three VPS do not establish rack/host/power separation. Request placement evidence without buying.

The adapted [existing probe](../../scripts/phase2_region_latency_probe.py) defaults to OCI verified-TLS regional API endpoints and documented OVH GRA/SBG S3 endpoints; AWS is historical opt-in only. It records DNS separately, successful connection/TLS time, resolved IP/family, raw timestamped samples, errors and median/p90. API/storage paths are **not VPS host paths**. RBX is in the shortlist but no verified representative TLS endpoint was selected; obtain an official endpoint or subsequently authorized test host, never label GRA measurements as RBX. Do not disable certificate checks to make a probe succeed.

Run from Liberia, no VPN/proxy, with a location/network label on Orange and Lonestar MTN, and fixed/mobile networks where available, at busy and quiet hours on at least three days (proposed measurement protocol). Example:

```sh
python3 scripts/phase2_region_latency_probe.py --network "Orange 4G Monrovia; direct; evening" --samples 20 OUTPUT.json
```

No live probe was run here: source location cannot be established from a tool shell. Current Liberia results are **NOT RUN**. After separately authorized hosting, measure Cloudflare-to-origin application p95/p99/error rates, uploads and R2 playback on real devices too; TLS API timing cannot establish user-perceived latency, guaranteed throughput or capacity. DNS and failed-address retries also affect total time; OS DNS lookup may exceed the socket timeout.

Final production/backup regions and Cloudflare processing locations require **#136 legal review** of jurisdiction, processor/DPA terms, cross-border transfer, deletion/holds, logs and media residency. A country label, EU marketing claim or encryption is not legal approval. R2 jurisdiction/location hints need independent review and account confirmation.

Both providers list general card acceptance, but no official Liberia-specific confirmation or actual billing test exists. Before **any** registration/card hold or paid commitment, obtain non-binding confirmation of Liberian organization/resident eligibility, exact Mastercard credit/debit/issuer requirements, billing address/3DS/currency and tax treatment. Oracle excludes PIN-only/virtual/prepaid cards in its FAQ; OVH lists Visa/Mastercard/Maestro subject to sales entity. Keep account verification evidence, legal organization details, invoices and emergency contacts outside the production tenancy. Use named IAM/delegated users, least privilege, MFA and offline recovery codes; contact provider support for verification/2FA lockout, never bypass identity checks. No supplier was contacted or message sent by this task. Procurement/payment eligibility remains **BLOCKED**.

## 5. Topologies, workload placement and quorum

| Option | Plans / indicative annual hosting | Placement and state | Failure limits |
| --- | --- | --- | --- |
| A Economy | VPS-2 manager + VPS-3 worker / $249.84 | Manager: host Nginx/tunnel, Gateway, Identity, privileged console, Audit and small telemetry. Worker: remaining nine APIs, their consumers, Content media, PostgreSQL and RabbitMQ. Isolate processes with budgets | One manager, DB and broker are SPOFs; worker loss stops stateful operations; no automatic failover |
| A Balanced | VPS-2 + VPS-4 / $382.44 | Same roles with larger state/media host. Twelve services always in scope; no feature removed | Closest to candidate 4/8 and 8/16–24 sizing; manager disk 75 GB is below approximate 80 GB target and must pass disk fit |
| B Recommended, conditional | 3 × VPS-3 / $443.52 | Three managers **schedulable** under resource limits. M1: primary PostgreSQL, Identity/Gateway/Audit/console. M2: PostgreSQL standby, Creators/Content/Moderation and bounded FFmpeg. M3: Business/Engagement/Points/Finance/Events/Advertising, consumers and bounded telemetry. Broker member on each | 2-of-3 control and broker quorum can survive one independently failing node; full application N-1, disk movement and DC separation are NOT proven |
| C OCI | Free/mixed or fully paid configurations in section 3 | Native VCN, manager/worker or three-manager topology; identical service/data/auth boundaries | Free reclamation/capacity and ARM gates; no assumed HA from node count |

Managers can run workloads in Swarm; draining them on a three-node cluster would leave no application hosts. Keep Raft/OS/control memory and CPU reserved, run no build tasks on managers, protect from FFmpeg/OOM/I/O starvation and keep immutable stateful placement. Multiple services on one host is not a new microservice architecture. Identity owns Notifications; Content owns images/media; Finance alone owns money; Points remain non-cash. No Kubernetes, Redis, public consumer/advertiser website or service mesh is introduced. Future Finance/Events/Advertising processes must be implemented before end-to-end sizing, not silently omitted from it.

Preferred B control-plane ingress replicas on at least two managers do not make a singleton DB or service available. Add stateless replicas only when measured survivor headroom supports them. Stateless Swarm failover does not move a local PostgreSQL/broker volume; pin members to explicit host/storage identities and use their actual replication. A rolling “start-first” update is allowed only where simultaneous replicas, locks and resources support it. For stateful nodes use service-specific upgrade/rejoin procedures, not blind Swarm rescheduling.

## 6. Deployment and network diagrams

```mermaid
flowchart TB
  U[Flutter users and privileged staff console]
  CF[Cloudflare DNS TLS and edge controls]
  R2[(Private R2 media and derivatives)]
  subgraph P[Proposed OVH three-server production]
    M1[Manager 1 - host Nginx and tunnel - DB primary]
    M2[Manager 2 - host Nginx and tunnel - DB standby - FFmpeg]
    M3[Manager 3 - APIs consumers and monitoring]
    N[Private inter-host transport - BLOCKED on verification or reviewed choice]
    S[Encrypted Swarm overlays - all twelve owning services]
    Q[Three pinned RabbitMQ members - quorum queues]
    M1 & M2 & M3 --- N
    N --- S
    S --> Q
    S --> M1
    M1 -. PostgreSQL TLS streaming .-> M2
  end
  B[(Independent OCI backup account - encrypted DB WAL objects and erasure journal)]
  AWS[AWS staging - unchanged and separately billed]
  U --> CF
  CF -- outbound tunnel connectors --> M1 & M2
  S --> R2
  M1 -. continuous WAL and daily backup .-> B
  R2 -. independent object inventory and copy .-> B
```

```mermaid
flowchart LR
  NET[Internet] --> EDGE[Cloudflare]
  EDGE --> T[Outbound cloudflared]
  T --> N[Host Nginx loopback]
  N --> G[Gateway verified TLS]
  G --> A[Private service overlays - HMAC and verified TLS]
  A --> DB[PostgreSQL 5432 TLS SCRAM service roles]
  A --> MQ[RabbitMQ 5671 TLS per-peer permissions]
  ADM[Named operator - MFA - approved source] --> SSH[Restricted SSH or audited provider console]
  PEER[Verified private node transport] --> SW[2377 TCP manager only - 7946 TCP UDP - 4789 UDP]
```

**Private-network feasibility is a release blocker, not a cheap-hosting assumption.** OCI uses VCN private node addresses, NSGs and private subnets/routes; constrain outbound traffic and confirm any NAT/public-IP cost. OVH vRack is documented for compatible Public Cloud/bare metal; inclusion in these VPS plans is unverified. Docker warns against exposing VXLAN 4789 on a public perimeter. An encrypted overlay alone does not justify public Swarm transport. Require provider-confirmed private NIC/transport for the exact plan; otherwise the VPS recommendation is unusable under the approved stack until a reviewed decision permits a host-level encrypted private transport. Such a VPN/transport dependency is **evaluated, not introduced or approved** here. If neither is available, choose OCI's native VCN or re-quote OVH Public Cloud; no public-4789 workaround. This can invalidate the advertised VPS economics.

Firewall design: default deny inbound IPv4/IPv6; no Internet 80/443 listener or public container ports. Nginx binds loopback for the local connector and reaches only Gateway/console over verified TLS/private networking. Allow 2377/TCP only between authorized managers and joining nodes as needed; 7946/TCP+UDP and 4789/UDP only within verified private node transport. DB 5432 and broker 5671 only to owning-service networks and restricted administration/replication; no public 5432/5672/15672/metrics/Docker API. Provider edge rules are additional, not a host firewall replacement. SSH keys only, root/password login disabled, named accounts/sudo/audit and restricted source or separately reviewed private access; break-glass provider console is MFA protected and tested. Outbound allow DNS/NTP, verified package/registry endpoints, Cloudflare Tunnel 7844/TCP+UDP, HTTPS R2/backups/approved email/FCM and validated provider APIs; pin services to private networks and bound egress. Actual allowlists await chosen networks/endpoints; none were configured.

## 7. PostgreSQL and RabbitMQ design

Self-managed PostgreSQL retains per-service databases/roles and runtime/migration ownership separation; no cross-service SQL. TLS `verify-full`, restricted pg_hba, SCRAM-SHA-256, unique secrets, app pool limits and global connection budget. Finance posting roles cannot mutate posted journals; recovery reconciles append-only/inbox/outbox invariants. Version and extensions must follow the supported reviewed baseline; no engine migration was performed.

Option A uses a single pinned primary on the worker. Option B uses primary M1, physical streaming standby M2 with separate disks; asynchronous replication means observed lag can lose data. Synchronous commit reduces that risk but can stop writes on standby loss; select explicitly after measured latency/durability review. **Recommend manual, fenced failover initially**: verify old primary powered off/fenced, check durable replay point, promote, change internal routing under change control, rejoin old primary only after rewind/reseed, reconcile Finance and deletion journal. No dual-primary promotion; two DB nodes are not a consensus system. Patroni/etcd is not added to the approved stack. Automated failover requires a separately reviewed fencing/consensus decision and tests. Replication is not backup and follows malicious deletion too.

RabbitMQ A is one durable node (SPOF). B has three persistent, pinned members, quorum queues for critical domain work, publisher confirms, durable post-commit ACKs, bounded message sizes, queue/disk/memory alarms and separate vhosts/accounts/producer-consumer permissions. A three-member queue needs two healthy members; avoid a two-member “HA” design. Existing Celery queues cannot simply be declared migrated: validate queue types, retry/TTL/dead-letter compatibility and in-flight migration with the canonical [catalogue](../../packages/contracts/events/catalogue.yaml). Retain maximum ten retries and approved quarantine/DLQ semantics, dedupe/event IDs and PostgreSQL obligations beyond DLQ expiry. Erlang distribution/cluster ports are private peer-only; management is private MFA-controlled access. Broker credentials/cookie/certificates are Docker secrets; TLS and actual listener rules must be tested. No default/legacy shared account is accepted.

## 8. Server sizing and ARM compatibility gates

Use #274 completed representative telemetry and later #160 load tests to replace every candidate. Collect per-process CPU p95/peak, RSS/working-set, OOM/restarts, steal, throttling, disk usage/IOPS/fsync p95, PostgreSQL connections/checkpoints/WAL/replication, broker memory/queues/confirm latency, FFmpeg elapsed/CPU/scratch per input class and network bytes. Include registration/login/step-up, feed/playback, uploads, privacy/audit recovery, Business, Finance reconciliation/payout sandbox, Events contention and Advertising; include notification dispatch, backup, restore and migrations. No users/second, upload throughput or FFmpeg speed is claimed.

Per-node acceptance is **peak demand plus OS/control/maintenance <=75% of usable CPU and RAM**, and reservations + new rollout/migration jobs must fit. A 6-vCore/12-GB node has at most 4.5 vCPU/9 GB available to **all** measured work under that target (usable RAM may be lower). Three such nodes leave at most 9 vCPU/18 GB on two survivors before other capacity restrictions; co-located DB/broker/FFmpeg I/O can defeat that arithmetic. Keep scratch and WAL budgets separate, alert before exhaustion, reserve space for restore/reseed and never trim unresolved obligations for disk space. Candidate normal-load envelopes for B: OS/control 1 vCPU/2 GB per node; DB up to 1 vCPU/2 GB on M1/M2; broker 0.5 vCPU/1 GB each; remaining per-node envelope 2 vCPU/4 GB for APIs/consumers/telemetry/media. These are **planning allocations**, not measured requests or deployed limits; at failover recalculate them. FFmpeg begins at **one concurrent job cluster-wide**, bounded CPU/RAM/time/input/scratch, and yields admission to transactional traffic; only increase after benchmark. This retains video functionality with queueing, not a feature deletion.

| ARM64 inventory inspected | Current evidence | Required proof before OCI ARM hosting |
| --- | --- | --- |
| Shared API/consumer image, all twelve service roles | `infra/docker/Dockerfile.service`; eight original APIs currently built; newer service code not all complete | Exact signed ARM64 manifest for shared image; all service/consumer imports, TLS, migrations and tests on native A1 |
| Python/Alpine pinned base, musl and hash-locked dependencies | Dockerfile and `requirements-dev.txt`; no multi-arch publication matrix in current CI | Resolve exact ARM64 base child digest; hash coverage/wheels for psycopg-binary, cryptography, Pillow, CFFI and all lock entries; do not bypass hashes/scans |
| Separate media image/minimal FFmpeg/x264 | APKBUILD declares `x86_64 aarch64`; Docker build installs nasm | Native ARM build including tool availability and x264/codec pipeline, file-only protocols, representative decode/encode/resource/security tests; declaration is not a successful build |
| Privileged Django web console image | Separate Dockerfile, same pinned base and web lock | ARM64 console build, TLS/session/CSRF/MFA/browser flows |
| PostgreSQL and RabbitMQ exact DHI images | Stack requires reviewed immutable provider digests | Inspect exact registry manifests, native ARM extensions/Erlang and storage/recovery tests; never infer from generic upstream ARM support |
| Docker Engine, host Nginx, cloudflared | Packages/digests not selected for OCI hosts | Supported ARM64 OS packages, tunnel/overlay/Swarm/failover and patch tests |
| Metrics/log/backup agents, scanners and signing tools | Runtime tool choices not yet approved | Exact architecture/package/manifests and restore/provenance verification |
| Flutter/Dart Android/iOS and console clients | Clients build independently of server ISA | Device/API/media/auth compatibility; iOS build remains on approved Apple tooling, not Linux A1 |

**ARM64 end-to-end verification is NOT RUN**, and Docker is unavailable in this shell. Current ubuntu-latest CI uses ordinary `docker build`; no ARM publish/scan/runtime evidence is inferred. Do not edit/rebuild staging images merely to test this proposal. Both AMD64 primary and ARM64 fallback need exact digest/SBOM/signature/vulnerability review; no mutable tags or QEMU benchmark claims. Native ARM validation and any CI matrix change are future separately scoped tasks under approved gates.

## 9. Security, observability and resource protection

Retain [canonical security assessment](PHASE-02_Production_and_Security_Assessment.md) HMAC/mTLS lifecycle and all 49 [STRIDE risks](DOC-203_STRIDE_Risk_Register.csv). Distinct caller/audience keys, verified TLS, nonce/time/body checks and replay defenses remain mandatory on private networks. Central Identity one-use purpose/resource/session-bound step-up, object rights and privileged MFA remain mandatory; no infrastructure shortcut grants Finance authority to another service. Secrets in Docker secrets or protected root-only host files for Nginx/tunnel; never bake into images/compose/logs. Keep 90-day rotation design where supported and immediate compromise rotation with overlap/revocation tests. Named organization account owners, offline MFA recovery and separation between production, backup, billing and registrar privileges are required.

Use existing instrumentation; small resource-bounded self-hosted metrics/log exporters/alert process share the hosting envelope. Exact collector stack/retention requires review, not a new unapproved monitoring dependency. Track customer-visible request success/latency, node/control health, DB/WAL/backup freshness, broker oldest obligation, FFmpeg queue age, R2 errors/usage, secret expiry and estimated project burn. Never log tokens/payment/private payloads; cap cardinality and log disk, rotate encrypted off-site evidence under legal retention. An **external** health/backup watchdog and reachable human escalation are needed to detect total-host failure; delivery/service cost and responder coverage remain unpriced. Synthetic incident must be received and acknowledged; console charts alone do not pass #145. Standard supplier support does not supply an application on-call engineer.

Nginx/Gateway enforce trusted-header overwrite, rate/body/time limits and fail-closed routing. CPU/memory/PID/file-descriptor/DB-connection/queue limits, media admission/backpressure and disk reserve protect transactional services. Validate OOM/decoder bombs, retry storms and disk-full behavior without deleting durable financial/audit/privacy recovery records. Source/SBOM/provenance/signature gates and vulnerability remediation remain mandatory under #147/#143; no new exception is granted by the budget. Paid security features are quoted if the control review finds the existing plan insufficient, rather than silently removing the control.

Billing design: separate project ledger for production **and staging**, quoted recurring and one-time charges; alert thresholds proposed at 50/75/90% of remaining annual allowance, daily review of actual and forecast burn and a named owner. Quotas/least-privilege provisioning, region/shape allowlists and no autoscale/purchase role reduce exposure. OCI budgets are **soft alerts**, not hard caps; stopping compute leaves disks/IP/backup charges. OVH renewal/term notices and payment reserves need monitoring. A card limit, prompt instruction or budget alert is not a guaranteed provider spending cap. Never automatically delete state or block required security/recovery to save money.

## 10. Disaster recovery and target feasibility

Daily encrypted PostgreSQL base backups plus continuous WAL to a separately controlled **other-provider** account; OVH primary uses OCI Standard object storage, with locally encrypted data and independently held keys. Use tested PostgreSQL base-backup/archive/recovery tooling; exact implementation/package is a later reviewed choice, not an assumed deployed pgBackRest agent. Candidate WAL segment timeout <=5 min and alarm at 10 min stale verified archive give margin for the **15-minute RPO**, but archival success, network outage and recoverable replay must be measured. Archive only completed, integrity-verified objects; do not prune WAL needed by retained backups. Thirty-day backup retention and monthly isolated restore remain DEC-P2-07 design values, subject to #136 deletion/holds. No cold archive tier with delayed retrieval is used to claim four-hour RTO.

Include roles/configuration, encrypted Swarm manager state/unlock material, broker definitions, exact image digests, object inventories and required media objects/derivatives, Finance reconciliation and the authoritative restore-safe deletion/legal-hold journal. R2-only media or a local snapshot is not independent recovery. Model backup GB as **total retained** compressed DB+WAL+objects+configs, not database size; one month of media replication can exceed the scenario's placeholder GB. Cross-account write-only backup credentials, restricted deletion authority and immutable/versioned retention where supported require legal/security review and pricing; encryption alone does not prevent a compromised producer from destroying its backups. Keys and journal must survive loss of the primary and backup tenant; test recovery access without production credentials. OCI-hosted fallback needs an independent OVH repository quote and restore test; OCI-to-OCI alone does not solve provider suspension risk.

DR runbook: incident triage and write freeze; establish deletion/hold journal freshness; fence old primary; recover private networking/Swarm and pinned images; restore base+WAL to declared recovery point; reconcile money/idempotency/queues/audit; re-apply deletions/visibility/session revocation **before ingress**; verify objects/tickets/ownership and customer flows; obtain change approval and reopen ingress. Proposed four-hour exercise budget: 30 min triage/fencing, 45 min hosts/network/images, 90 min fetch+restore+WAL, 45 min invariants/privacy checks, 30 min controlled reopening. These are target allocations, **not timings**. Restore 50 GB in 90 min requires at least ~9.3 MB/s before decompression/WAL/validation; verify effective speed and provisioning time. Protect preserved recovery evidence during incident response; rotate compromised access after trusted access is established.

| Existing target | Feasibility conclusion | Required evidence / explicit proposal |
| --- | --- | --- |
| 99.9% monthly availability | **UNPROVEN** for A/B/C; A has several SPOFs; B control/broker quorum is not whole-application/DC HA | Gateway SLI including dependency outages; 43.2 min outage budget in a 30-day month. One four-hour incident exceeds it. No SLO downgrade approved |
| RPO <=15 min | Plausible only with verified continuous WAL, independent copy and deletion journal/media recovery | Archive freshness, failed-upload alerts and isolated PITR corruption/loss tests; asynchronous standby alone insufficient |
| RTO <=4 h | **NOT RUN**; stock/account suspension/human availability may exceed it | Timed cross-provider whole-application restore, measured dataset/network/keys/replay and reachable responders |
| >=25% resource headroom | **NOT MEASURED** | #274 full telemetry plus all-twelve-service expected-peak, update/migration/backup and N-1 tests; no hardware purchase from idle staging readings |

Decision proposal **DR-INF-03**: retain all targets as acceptance criteria and keep production NO-GO until measured; prefer this within the existing ceiling. An alternative requiring explicit owner approval is a recovery-oriented operating level for node loss (RPO <=15 min/RTO <=4 h as measured objectives, publish measured availability after a proposed 90-day observation, no 99.9% commitment). Compensating controls: independent WAL/object copies, manual fencing, bounded media concurrency, external monitoring and outage disclosure. This alternative changes acceptance and cannot be silently adopted; commercial/legal review must decide service commitments. Raising the budget for demonstrated HA is another future owner option, **not authorized by this design**. Full product features and security remain mandatory in every option.

## 11. Production budget, separately funded staging and overall exposure

The [same canonical calculator](../../scripts/phase2_oci_ovh_cost_model.py), [inputs](../evidence/phase2-2026-11-30-oci-ovh/budget_inputs.json) and [generated output](../evidence/phase2-2026-11-30-oci-ovh/budget_output.json) now apply DEC-P2-20. No competing calculator was created. Historical DEC-P2-19 inputs/output and the USD1,767.19/1,959.58/2,109.93 findings remain retrievable at merged PR #341 / `7b4b556`; they are not current production totals. AWS staging is excluded from **both** production subtotal and10% production contingency; it remains USD1,200/year in overall exposure.

| USD per year unless stated | Economy <=500 | Balanced <=750 | Recommended <=1,000 |
| --- | ---: | ---: | ---: |
| Production compute + local NVMe + primary IPv4 (indicative) |249.84|382.44|443.52|
| R2 media100/250/500GB monthly average,10GB free assumed available |16.20|43.20|88.20|
| R2 A/B operations within modeled free tiers |0.00|0.00|0.00|
| Independent OCI retained encrypted backup50/100/200GB |15.30|30.60|61.20|
| Backup requests100,000/month, first50,000 free |0.20|0.20|0.20|
| Domain renewal, owner-reported |10.00|10.00|10.00|
| PostgreSQL/RabbitMQ/FFmpeg/telemetry software license fees |0, resources in hosts|0, resources in hosts|0, resources in hosts|
| Baseline transfer within included allowances |0 conditional|0 conditional|0 conditional|
| **Known production recurring operating expenses** |**291.54**|**466.44**|**603.12**|
| Known production one-time expenses (setup/drills still unpriced) |0.00 known|0.00 known|0.00 known|
| Known release fees retained inside requested production planning sensitivity: Apple90 annual + Google25 once |115.00|115.00|115.00|
| **Known production planning contingency base** |**406.54**|**581.44**|**718.12**|
|10% contingency on that base, excluding staging |40.65|58.14|71.81|
| **Known first-year production planning total** |**447.19**|**639.58**|**789.93**|
| **Remaining within scenario ceiling for unpriced production costs AND their contingency** |**52.81**|**110.42**|**210.07**|
| Separately funded AWS staging:100/month ×12 |1,200.00|1,200.00|1,200.00|
| **Known overall first-year project exposure, without double counting release fees** |**1,647.19**|**1,839.58**|**1,989.93**|
| Budget acceptance |**BLOCKED**|**BLOCKED**|**BLOCKED**|

The owner-requested three totals are reproduced exactly programmatically. Known production one-time0 means **no priced amount**, not free implementation/recovery work; `null` setup/review rows remain unresolved. Apple90/year and Google25 once are owner-reported distribution inputs retained **conservatively inside** the production sensitivity to reconcile DEC-P2-20. They are also reported in the release category, once only in overall exposure. This does not make app-store fees hosting charges or automatically fund release work. Actual already-paid/renewal/invoice coverage still needs evidence. Public [Apple](https://developer.apple.com/programs/enroll/) pricing is99/year; it does not silently overwrite the owner's90. [Google](https://support.google.com/googleplay/android-developer/answer/6112435) lists25 once.

| Expense/funding classification | Current treatment and approval boundary |
| --- | --- |
| Production hosting/support | Hosting, storage/R2/requests/transfer, DB/broker/media resources, domain, email, monitoring/alert delivery, control-required security services, backup/restore/WAL/snapshots, SRE/DBA/on-call, provider tax/FX/card charges and setup/recovery work belong in production operating/one-time forecasts and the production ceiling |
| Separately funded staging | Owner-confirmed100/month; never charged to production contingency/subtotal. Detailed bill coverage/additional costs are unpriced staging exposure, not silently zero |
| Known release distribution | Apple90 annual and Google25 once shown separately;115 total remains inside this conservative production sensitivity as requested, and is not added again to overall exposure |
| Mandatory release/assurance requiring separate project funding review | Independent security/penetration/retest, accounting assurance, legal/privacy/residency/store review, CI/build/signing/distribution overages and commercial payment/ad/store operating charges. Quotes/scope/funding allocation remain open; infrastructure-specific portions must be charged to production if applicable, not hidden in a separate category. Separate project funding is **not approved** by this classification proposal |

**Unpriced production inputs (8):** transactional email/operational alert delivery; external monitoring/log retention; required paid security/Cloudflare controls; provider snapshot options; retained media/WAL growth/restore compute/excess transfer; SRE/DBA/incident response/re-review; tax/FX/provider payment charges; initial setup/migration/recovery drill/organization verification. **Unpriced release/project inputs (5):** CI/registry/build/signing/distribution overages; live commercial/store/financial operating charges; independent security test/retest; independent accounting; qualified legal/privacy/residency/store review. Additional staging invoice coverage remains separately `null`. A missing amount is named in its category, never treated as0 or a waiver. Scope allocation of a mixed review/CI cost must be approved and its infrastructure portion included before production acceptance.

For Recommended,210.07 is **not approved spend**. With10% contingency also applied to newly priced production lines, only about190.97 of additional base production expenses can fit; new release/project quotes add to overall exposure and retain their own funding/release gates. No overall project ceiling is asserted by DEC-P2-20, and separately funded staging does not imply funding for independent reviews. No promotional continuation, fixed renewal price, free labor or unused account-wide free tier is guaranteed.

Backup/free-tier sensitivities are necessary to complete costs: if all modeled500GB of R2 objects require an independent copy, a200GB repository cannot hold that uncompressed copy before DB/WAL/versions. Raising only retained backup to500GB gives **890.91** known production including contingency. If R2 account-wide free storage/A/B allowances are already consumed elsewhere, baseline Recommended becomes **898.83**. Combining those two explicit sensitivities gives **999.81** before all remaining unpriced production inputs. These are programmatically checked scenario sensitivities using the existing model, **not measured demand or quotes**, and do not replace the owner's789.93 baseline. A protected inventory/retention/rebuild policy must establish which objects and how much WAL/DB data actually need retention.

R2 [pricing](https://developers.cloudflare.com/r2/pricing/) remains0.015/GB-month,4.50/million A,0.36/million B with monthly rounding/free tiers; credits are account-wide. OCI backup storage is0.0255/GB-month without assumed storage credit;100GB additional retained copy costs30.60/year before requests/transfer. Effective restore network/provisioning/key costs remain unpriced and untested. **DR-INF-04's former staging-scope conflict is RESOLVED; complete production cost/funding/custody/on-call acceptance remains BLOCKED.**

## 12. Scaling strategy and additional annual cost

No arbitrary concurrent-user promise: establish accepted capacity **C** from full-flow tests with p95/p99 latency/error SLOs, upload completion and 25% headroom. Proposed decision triggers below are design candidates, not deployed thresholds; store exact thresholds in reviewed operations configuration after #274/#160. Observe busy-hour and sustained-window demand, not a single spike. Every scaling action also requires platform-revenue/cash-runway and total-budget review; no automatic financial commitment.

| Stage / measured trigger | Response retaining full application | Indicative incremental annual price, before extras |
| --- | --- | --- |
| Users/API demand >=70% of tested C for 3 busy days, or CPU/RAM exceeds 75% for 15 min | Profile first; pool/index/backpressure; then add one VPS-3 stateless node while retaining three managers | **+$147.84/year** at advertised price; private transport/support/backup/tax extra |
| FFmpeg oldest ready job > reviewed completion objective for 15 min, or measured encode demand exceeds one job's available CPU-time | Increase concurrency only if transactional headroom holds; otherwise dedicated VPS-4 media worker, bounded input/scratch | **+$280.44/year** indicative; no unsupported jobs/min estimate |
| PostgreSQL p95 commit/connection wait exceeds accepted latency or DB CPU/RAM >75%, replication freshness threatens RPO | Query/pool/index work; separate DB capacity or VPS-3 to VPS-4 replacement | **+$132.60/year per node** price difference; overlap/reseed/storage/tax extra |
| RabbitMQ oldest critical queue age exceeds its accepted obligation deadline, queues grow for 15 min, or memory/disk alarms | Resolve consumer fault/retry poison first; tune bounded consumers; separate broker resources after quorum test | VPS-3 member **+$147.84/year**; preserve odd tested quorum membership, not arbitrary fourth voter |
| Disk/media/retained backups >=70% used or forecast exhaustion in 30 days | Preserve retention/obligations; expand reviewed capacity before 80%; no automatic deletion | R2 +100 GB = **+$18/year**; OCI Standard backup +100 GB = **+$30.60/year**, plus operations/transfer |
| Network p95 throughput >70% tested sustainable bandwidth or transfer forecast reaches 80% included OCI tier | Measure path/codec delivery; review media costs and provider tiers | EU OCI excess +1,000 GB/month = **+$102/year**; Africa **+$600/year**; R2 extra 1m A/month +$54/year, 1m B +$4.32/year once allowances exhausted |
| Revenue/cash runway cannot cover measured forecast plus contingency | Owner resolves funding and queue/admission policy before scaling | No spending or feature deletion inferred; production remains blocked if mandatory capacity cannot be funded |

Scale stateless replicas separately from DB/broker/media; use owning-service interfaces, per-service database ownership and event IDs so nodes can move providers without app redesign. Standard PostgreSQL physical migration requires matching versions/architecture compatibility; cross-ISA use tested logical/backup restore path, not a copied data directory assumption. Account for temporary overlap, egress, restore, image rebuild and domain cutover approval. Paid A1 incremental 1 OCPU+4 GB is $140.16/year gross, and +100 GB balanced disk is $51/year before extras. Larger regional failure-domain separation/automated failover is a separately costed HA decision.

## 13. Outstanding decisions and acceptance gates

DEC-P2-20 production-only ceiling/separately funded unchanged staging and conditional OVH OptionB/OCI paid fallback preference are **already owner direction**; do not ask again. DEC-P2-19 provider restriction remains in force. Remaining decisions use mandate section 8:

| ID / blocking requirement | Options and recommendation | Security, financial, operational effect / delay | Exact review wording |
| --- | --- | --- | --- |
| DR-INF-01 / #139 final region/quote and acceptance | Provider/OptionB preference resolved conditionally by DEC-P2-20; retain A alternatives and paid OCI fallback. Obtain exact region/renewal/stock/placement evidence | No remaining request to select the same provider/topology; physical separation/whole-app HA not proven. Delay blocks procurement | “I accept [final region, renewable quote and dated validation references] for the conditionally selected OptionB, subject to all remaining controls/gates. No purchase, deployment or Phase3.” |
| DR-INF-02 / private transport, INF-03/04/07 | Verified private transport on exact VPS; reviewed host encrypted private transport; OCI native VCN; re-quoted OVH Public Cloud. Prefer native verified private network; no new dependency implicitly selected | Public VXLAN prohibited; additional runtime/keys/I/O/cost require architecture/security review. Delay leaves cheap VPS infeasible | “I approve [documented private transport and exact dependency, if any] after [architecture/security review], preserving per-peer auth and private Swarm/DB/broker traffic. No infrastructure execution authorized.” |
| DR-INF-03 / availability/recovery/headroom evidence | DEC-P2-20 retains all targets; collect actual measurements, do not request target retention again | No waiver/relaxation approved. If measured inability is found, submit an exact evidence-based amendment with residual risks, compensating controls and scaling costs | “I accept [measured target results and residual-risk review] against99.9%, RPO15m, RTO4h and25% headroom; no spending/deployment/Phase3.” Any target change needs separate exact approval |
| DR-INF-04 / complete production expenses, release funding, custody and on-call | **Former staging-scope conflict resolved by DEC-P2-20.** Obtain missing8 production/5 release quote scopes, funding allocation, domain/backup holders and responder evidence | Known789.93 leaves210.07 including additional contingency; no automatic funding/spending or free assurance. Delay blocks complete cost acceptance | “I accept [itemized production recurring/one-time/contingency forecast withinUSD1000, separate staging and release-funding records, actual quote scopes/custodians/responders]. This authorizes no spending, staging change, deployment or Phase3.” |
| DR-INF-05 / #136 residency and data processing | Qualified legal review of primary/backup/R2/email/support processing; final region follows measured Liberia paths | Encryption/country marketing is insufficient; legal/review costs unknown. Delay blocks final region, not latency tooling | “I approve [region/processor/transfer and deletion arrangements] based on [qualified legal review and latency evidence], subject to all remaining gates; no production activation.” |

Required evidence before P2-E22 acceptance: dated exact renewable provider/private-network/backup terms; complete production forecast and separately visible staging/release/project exposure; measured-demand sizing plan reviewed against #274 (runtime verification retained at later mandatory gates); region/processor/payment/account confirmation; exact ARM or x86 image validation plan; documented residual risks and actual architecture/security/recovery review. Future deployment must additionally pass #144 restore/PITR, #145 incident delivery, #146 authorization, #147 provenance, #160 load and #162 rollback/failure tests. Owner approval of this proposal cannot fabricate those results or the independent Stage 1/2 signatures. All other Phase 2 gates remain as recorded.

## 14. Change control, review evidence and rollback

This is one independently testable **Phase 2 infrastructure redesign** task. Canonical authorities updated together: ADR-023 and INF-01..14 registries; owner decision; security/risk cross-references; index/archive; phase report/tracker; cost/latency tools and focused tests. [Evidence and validation](../evidence/phase2-2026-11-30-oci-ovh/README.md) distinguish research, arithmetic, test results and NOT RUN runtime/payment/legal evidence. Existing AWS price extracts/calculator remain historical and reproducible; the production candidate now points here. Deployment/network diagrams above are design only; staging as-built remains its own authority.

Rollback for this documentation/tool change is a reviewed Git revert of the redesign commit(s). Preserve DEC-P2-19 and DEC-P2-20 as owner history even if revising a design; reverting code cannot authorize AWS production or alter the ceiling. No infrastructure, data or DNS rollback is needed because none was changed. **P2-E22 BLOCKED, Phase 2 BLOCKED, production NO-GO, Phase 3 NOT AUTHORIZED.**

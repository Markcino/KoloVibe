# OCI/OVH infrastructure research evidence

Research date **30 November 2026**. Original redesign started at `5969f318` (merged PR #340); DEC-P2-20 reconciliation starts at merged PR #341 / `7b4b556`. Supports the [canonical production design](../../architecture/PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md); it is not a purchase, reviewer signature, workload benchmark or eligibility guarantee. Source dates below distinguish supplier publication metadata from our retrieval date. Undated live pages were checked on the research date; revalidate quotes before any future approval.

| Artifact | Meaning |
| --- | --- |
| [oci_price_extract.json](oci_price_extract.json) | Seventeen exact public Oracle API SKU records with original units, USD tiers and supplier `lastUpdated` 2026-11-02T14:49:49.342Z; retrieval timestamp recorded in the artifact. No account credentials used |
| [budget_inputs.json](budget_inputs.json) | Advertised OVH “from” rates, official R2/store/backup rates, explicit scenario demand/contingency sensitivities and null mandatory inputs. Workload/contingency quantities are proposals, not measured demand. Staging USD100/month, domain USD10/year, Apple USD90 and Google USD25 are owner-reported; staging period explicitly confirmed |
| [budget_output.json](budget_output.json) | Reproducible annual line calculations. DEC-P2-20 production-only totals447.19/639.58/789.93; all three acceptance verdicts BLOCKED on unpriced costs/quotes; staging1200/year separately visible and excluded from production contingency; unknown expenses are named and never added as zero |

Reproduce from repository root:

```sh
python3 scripts/phase2_oci_ovh_cost_model.py docs/evidence/phase2-2026-11-30-oci-ovh/budget_inputs.json /tmp/kolovibe-budget.json --oci-prices docs/evidence/phase2-2026-11-30-oci-ovh/oci_price_extract.json
python3 -m unittest scripts.test_phase2_oci_ovh_infrastructure
```

## Official source register

| ID | Official source / publication date if stated | Verified use / limit |
| --- | --- | --- |
| O1 | [Oracle public USD pricing API](https://apexapps.oracle.com/pls/apex/cetools/api/v1/products/?currencyCode=USD), metadata 2 November 2026 | Exact A1/E4/E5/X9, disk capacity/VPU, object storage/requests and regional egress tiers; extract above |
| O2 | [Oracle global price list PDF](https://www.oracle.com/pl/a/ocom/docs/corporate/pricing/oracle-paas-and-iaas-global-price-list.pdf), 1 November 2026 edition | Current opening page and compute/storage tables checked, including rendered pages 54,55,73 (one-based). Historical search snippets show older editions; current opened document governs |
| O3 | [OCI price list](https://www.oracle.com/cloud/price-list/), live | OCPU/vCPU distinction and paid-tenancy free A1 allowance; dynamic price cells absent in text, use API rather than invented values |
| O4 | [Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm), live | Current guide 1,500/9,000 A1 allowance versus API/paid tier 3,000/18,000 conflict; home region, capacity errors, 200 GB disk, minimum boot and reclamation criteria |
| O5 | [Free Tier FAQ](https://www.oracle.com/cloud/free/faq/), live | No free SLA/support, card limitations, idle-account suspension, contact support for signup/MFA. No explicit Liberia/card-issuer eligibility found |
| O6 | [Signup guide](https://docs.oracle.com/en-us/iaas/Content/GSG/Tasks/signingup_topic-Sign_Up_for_Free_Oracle_Cloud_Promotion.htm), live | Major-logo non-PIN card guidance is not Liberia-specific acceptance |
| O7 | [Compute shapes](https://docs.oracle.com/en-us/iaas/Content/Compute/References/computeshapes.htm), live | Shape units, capacity/network limits need selected-region/account confirmation |
| O8 | [VCN pricing](https://www.oracle.com/cloud/networking/virtual-cloud-network/pricing/), live | Within-region transfer and first 10 TB egress; actual API uses 10,240 GB tier |
| O9 | [Budgets](https://docs.oracle.com/en-us/iaas/Content/Billing/Concepts/budgetsoverview.htm) and [cost best practices](https://docs.oracle.com/en/solutions/oci-best-practices/track-and-manage-usage-and-cost1.html), live | Budget soft alerts do not prevent excess charges |
| O10 | [Regions/ADs](https://docs.oracle.com/en-us/iaas/Content/General/Concepts/regions.htm) and [regional API reference](https://docs.oracle.com/en-us/iaas/api/), live | OCI shortlist/AD count/API hostname pattern, not measured latency |
| O11 | [Cloud security](https://www.oracle.com/security/cloud-security/) and [Oracle security briefing](https://www.oracle.com/in/a/ocom/docs/cloud-security.pdf), briefing copyright 2023 | Core NSGs/baseline DDoS versus separately priced security products; no whole-application attack guarantee |
| O12 | [Public IP networking training](https://www.oracle.com/a/ocom/docs/cloud/virtual-cloud-network-100.pdf), historical | Describes no IP charge; current tariff/account confirmation still outstanding, not a guaranteed current quote |
| V1 | [OVH Worldwide VPS](https://www.ovhcloud.com/en/vps/), live VPS 2027 range | VPS-2/3/4 specs and USD **from** rates; included IP/backup/anti-DDoS/traffic. Renewal, term, exact region/stock and Liberia billing not verified |
| V2 | [VPS options](https://www.ovhcloud.com/en/vps/options/), live | Snapshot/backup options distinct; selected disk/term pricing not returned as a verified quote |
| V3 | [Public Cloud prices](https://www.ovhcloud.com/en/public-cloud/prices/) and [October price change](https://blog.ovhcloud.com/en/posts/public-cloud-pricing-update-october-2026/), effective 1 October 2026 | d2 hourly sizing and separate IPv4/B3 storage; do not compare an old included bundle |
| V4 | [VPS price evolution](https://blog.ovhcloud.com/en/posts/pricing-evolution-of-public-cloud-bare-metal-and-vps-at-ovhcloud/), March 2026 announcement | Historical price/term change; older VPS 2026 references are not VPS 2027 quotes |
| V5 | [Bare-metal catalogue](https://www.ovhcloud.com/en/bare-metal/prices/), [Kimsufi](https://www.kimsufi.com/en-gb/) and [availability](https://www.ovhcloud.com/en/bare-metal/regions-availability/), live | Dedicated options evaluated, no exact stock/renewal/private-NIC quote accepted |
| V6 | [vRack](https://www.ovhcloud.com/en/network/vrack/), [Public Cloud vRack guide](https://docs.ovhcloud.com/en/guides/public-cloud/network-services/vrack), live | Compatible products/regions only; no proven inclusion in selected VPS plans |
| V7 | [VPS FAQ](https://docs.ovhcloud.com/en/guides/bare-metal-cloud/virtual-private-servers/vps-faq), [secure VPS](https://docs.ovhcloud.com/en/guides/bare-metal-cloud/virtual-private-servers/secure-your-vps), [edge firewall](https://docs.ovhcloud.com/en/guides/bare-metal-cloud/dedicated-servers/firewall-network), live | Operator OS security, upgrade/downgrade and layered firewall responsibilities |
| V8 | [Payments](https://www.ovhcloud.com/en/terms-and-conditions/payment/), live | General Visa/Mastercard/Maestro; country/card/account acceptance still BLOCKED |
| V9 | [Account FAQ](https://docs.ovhcloud.com/en/guides/account-and-service-management/account-information/faq-account-management) and [2FA](https://docs.ovhcloud.com/en/guides/account-and-service-management/account-information/secure-ovhcloud-account-with-2fa), live | Delegated account recovery/verification; no assumed response/reinstatement time |
| V10 | [Standard support](https://www.ovhcloud.com/en-gb/support-levels/standard/) and [support FAQ](https://docs.ovhcloud.com/en/guides/account-and-service-management/account-information/faq-support), live | Standard support is default; first-response objective is not service restoration or staffed KoloVibe on-call |
| V11 | [S3cmd endpoint](https://docs.ovhcloud.com/fr/guides/storage-and-backup/object-storage/s3-s3cmd) and [controller delivery endpoint examples](https://docs.ovhcloud.com/pl/guides/hosted-private-cloud/opcp/install-controller), live | Official SBG/GRA S3 TLS hosts for regional-path probe, not VPS or private networks |
| V12 | [OVH regions](https://us.ovhcloud.com/about/global-infrastructure/expansion-regions-az/) and [Looking Glass](https://lg.ovh.net/), live | GRA/SBG/RBX shortlist; don't infer three-AZ placement or Liberia latency from map/status |
| C1 | [R2 pricing](https://developers.cloudflare.com/r2/pricing/), updated 30 October 2026 | Standard storage/request rates/free allowances/rounding/egress, not total cost of every delivery product |
| C2 | [Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/), updated 18 November 2026 | Outbound connectors; AOP is not applicable to a tunnel route; origin credentials/local TLS still protected |
| A1 | [Apple membership](https://developer.apple.com/programs/enroll/), live | $99/year baseline; enrollment/waiver/local taxes not assumed |
| A2 | [Google Play setup](https://support.google.com/googleplay/android-developer/answer/6112435), live | $25 one-time; actual existing membership and country acceptance unknown |
| T1 | [Docker overlay](https://docs.docker.com/engine/network/drivers/overlay/) and [Swarm administration](https://docs.docker.com/engine/swarm/admin_guide/), live | Private internode ports, overlay encryption performance cost, quorum/scheduling limits; no public VXLAN workaround |
| T2 | [RabbitMQ quorum queues](https://www.rabbitmq.com/docs/quorum-queues), live 4.4 docs | Majority availability, queue migration/behavior differences; actual pinned image version must be validated |
| T3 | [PostgreSQL standby](https://www.postgresql.org/docs/current/warm-standby.html), live current docs | Streaming/synchronous replication concepts; do not infer a PostgreSQL engine upgrade |

Attempted non-authenticated OVH public catalogue retrieval returned HTTP 400 `invalid ovhSubsidiary` (WS, WE, US, CA); no repeated API workaround, no account, no basket/checkout or price commitment. Catalogue API quote evidence is **BLOCKED**; V1 advertised rates remain indicative. Unavailable documentation URLs supplied no evidence and were not used to establish facts. No supplier latency/performance/security assurance result was fabricated.

## Validation and remaining evidence

Validation results and exact CI head are recorded in the [Phase 2 report redesign addendum](../../governance/phases/PHASE-02_Completion_Report.md#ociovh-redesign-addendum--30-november-2026). Focused tests exercise missing-cost fail-closed behavior, budget overrun, request rounding, numeric validation, recorded model reproducibility and offline probe success/failure. They are **not** production acceptance tests.

NOT RUN: Liberia live probes; native ARM builds/registry manifests; twelve-service expected-peak/IO/network tests; account/card verification; restore/PITR/failover and external incident delivery. BLOCKED: provider stock/renewal/private-network/backup quote, complete production quotes and separately visible staging/release/project exposure (DEC-P2-20 resolves the earlier staging-scope conflict), qualified legal/security/accounting review and architecture/owner acceptance. These do not count as PASS.


## DEC-P2-20 financial and provider verification

This updates the **same** calculator/inputs/output; historical DEC-P2-19 scope and OVER_BUDGET outputs remain at `7b4b556` in Git, not as a competing active calculator. The production ceiling is1000/year; staging1200/year is separately funded. Known annual production operating totals291.54/466.44/603.12 plus known release fees115 retained within the requested sensitivity and10% contingency yield447.19/639.58/789.93. Overall known exposure including staging is1647.19/1839.58/1989.93, with release fees counted once.8 production,5 release/project and additional staging invoice-coverage lines remain unpriced. This is partial exposure, not a funded forecast. Mixed review/CI charges require scoped allocation before acceptance.

Additional public-source checks,30 November2026; no login, checkout, account/card hold, supplier message, SSH or infrastructure action:

| Requirement | Actual finding / evidence status |
| --- | --- |
| Renewal/contract | Published [VPS conditions WS4.1](https://storage.gra.cloud.ovh.net/v1/AUTH_325716a587c64897acbef9a4a4726e38/contracts/555b2dd-Conditions_Particulieres_VPS-WS-4.1.pdf), dated10April2025, describe term renewal and continued billing of disabled services; [commitment guide](https://docs.us.ovhcloud.com/en/account/billing/manage-commitments) shows monthly billing can still carry a longer obligation. These are **not** a Liberia sales-entity VPS-3 renewal quote or legal approval. Exact applicable terms/cancellation/renewal price BLOCKED; do not enter the commitment flow |
| Plans/stock | [VPS page](https://www.ovhcloud.com/en/vps/) still lists VPS-3 at USD12.32/month **from**,6vCore/12GB/100GB NVMe. A published plan is not stock reservation, three-host anti-affinity or account eligibility. Exact configurator fetches encountered redirect loops; no usable renewal/stock evidence obtained, and repeated retrieval stopped |
| Liberia/Mastercard | [Payment page](https://www.ovhcloud.com/en/terms-and-conditions/payment/) lists general Mastercard acceptance; no supplier evidence confirms this Liberian customer/card issuer/3DS/billing address. BLOCKED, no card test or contact performed |
| Private transport | [VPS page](https://www.ovhcloud.com/en/vps/) contrasts its VPS with Public Cloud vRack; [vRack](https://www.ovhcloud.com/en/network/vrack/) and [US vRack SLA](https://us.ovhcloud.com/legal/sla/vrack/) cover compatible services only. No private NIC/vRack evidence for exact VPS-3. A networking menu/SLA is not proof of inclusion. BLOCKED; no VPN dependency approved and no public Swarm/overlay/DB/broker exposure |
| Firewall/DDoS | Public [edge-firewall guide](https://docs.ovhcloud.com/en/guides/bare-metal-cloud/dedicated-servers/firewall-network) and VPS page document provider capabilities/anti-DDoS. Source capability only; actual IPv4/IPv6 rules, bypass rejection and application DDoS/resource tests NOT RUN. Retrieved guide pages subsequently hit redirect loops; no account control accepted from a snippet |
| Failure domains | VPS conditions describe shared host resources; provider-selected country/DC does not promise three independent physical hosts/racks/power. Actual placement/anti-affinity evidence BLOCKED; no application99.9% achievement inferred from vRack/VPS SLA |
| #274 sizing | Issue/comments re-read:101 samples/about1.7h remains the latest recorded24h attempt, no completed full-product measurement. Production all-twelve-service expected-peak/IO/network/maintenance/survivor sizing BLOCKED; no staging action repeated |
| Liberia latency | Existing credential-free verified-TLS regional probe is ready; no confirmed Liberia source/network data available. Actual Liberia probe NOT RUN; no geographic inference from workstation timezone |
| #136 legal/residency | Issue remains OPEN. Final primary/backup/R2/email/support processing and exact terms need qualified review; no legal status or approval fabricated |
| PostgreSQL | Canonical primary/standby/verified TLS/SCRAM/WAL/manual fencing/PITR and restore-safe erasure design retained. Actual replication-loss/PITR/restore/failover timing NOT RUN; design review remains required |
| RabbitMQ | Three pinned quorum members, confirms/durable post-commit ACK/private distribution and durable obligation recovery retained. Exact-version queue/Celery migration and node-loss/recovery tests NOT RUN |
| OCI ARM64 | Existing per-image/dependency/native-test inventory retained; declared aarch64/ordinary CI do not prove native A1 signed images. Native builds/exact manifests and all-service/media/DB/broker/agent validation NOT RUN; no new image/CI dependency introduced |
| Backup/complete OPEX | Existing documented rates reused, no free-independent-copy assumption. Current200GB retained repository versus modeled500GB media needs actual inventory/DB/WAL retention accounting. Existing-model sensitivities:500GB backup890.91, exhausted R2 free allowances898.83, combined999.81, before other mandatory unpriced costs. All are assumptions, not quotes or measured demand; complete OPEX BLOCKED |

The WS contract and US support/SLA documents are public research only; applicability to the eventual Liberia sales entity and VPS2027 order must be reviewed. This task does not accept a contract, contact a provider, approve spending, or turn missing evidence into PASS.

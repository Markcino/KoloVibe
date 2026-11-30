# OCI/OVH infrastructure research evidence

Research date **30 November 2026**. Starting repository `5969f318` (merged PR #340). Supports the [canonical production design](../../architecture/PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md); it is not a purchase, reviewer signature, workload benchmark or eligibility guarantee. Source dates below distinguish supplier publication metadata from our retrieval date. Undated live pages were checked on the research date; revalidate quotes before any future approval.

| Artifact | Meaning |
| --- | --- |
| [oci_price_extract.json](oci_price_extract.json) | Seventeen exact public Oracle API SKU records with original units, USD tiers and supplier `lastUpdated` 2026-11-02T14:49:49.342Z; retrieval timestamp recorded in the artifact. No account credentials used |
| [budget_inputs.json](budget_inputs.json) | Advertised OVH “from” rates, official R2/store/backup rates, explicit scenario demand/contingency sensitivities and null mandatory inputs. Workload/contingency quantities are proposals, not measured demand. Staging USD100/month, domain USD10/year, Apple USD90 and Google USD25 are owner-reported; staging period explicitly confirmed |
| [budget_output.json](budget_output.json) | Reproducible annual line calculations. All three budget verdicts OVER_BUDGET after owner-confirmed staging input; acceptance BLOCKED; unknown expenses are named and never added as zero |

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

NOT RUN: Liberia live probes; native ARM builds/registry manifests; twelve-service expected-peak/IO/network tests; account/card verification; restore/PITR/failover and external incident delivery. BLOCKED: provider stock/renewal/private-network/backup quote, detailed staging invoice/full-project forecast and constraint reconciliation (confirmed USD1200/year staging exceeds USD1000 project ceiling), qualified legal/security/accounting review and architecture/owner acceptance. These do not count as PASS.

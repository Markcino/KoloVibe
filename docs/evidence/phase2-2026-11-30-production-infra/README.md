# Production infrastructure price evidence — 30 November 2026

> **HISTORICAL AWS RESEARCH — superseded production selection.** DEC-P2-19 restricts production hosting to OCI/OVHcloud and total project planning to $1,000/year. Original AWS extracts/calculations below remain reproducible; see [current research](../phase2-2026-11-30-oci-ovh/README.md).

Supports the [production AWS architecture proposal](../../architecture/PHASE-02_Production_AWS_Architecture_PROPOSED.md) (DEC-P2-17 section 7). Research only. No AWS account was used and nothing was created or purchased.

| File | What it is |
| --- | --- |
| `aws_price_list_extract.json` | Public on-demand and 1-year no-upfront reserved list prices for the regions af-south-1, eu-west-1, eu-west-3, eu-central-1 and us-east-1. Read from the AWS Price List Bulk API (`https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/<offer>/current/region_index.json`) on 30 November 2026. The EC2 offer version is 20261124231417 (published 2026-11-24T23:14:17Z); the other offers' version lines are in `offer_versions`. |
| `cost_model_output.json` | Output of `python scripts/phase2_production_cost_model.py aws_price_list_extract.json cost_model_output.json`. It holds the per-line monthly costs for each region, option (A RDS, B Patroni) and term. |

## Limits of this evidence

- These are list prices. Taxes, credits, negotiated discounts, Savings Plans and reserved RDS are excluded.
- The workload numbers in the model are **assumptions**, not measurements. Issue #274 must replace them before any purchase.
- Price availability shows that AWS sells a product in a region. It does not prove that capacity is available in a given account.
- Latency from Liberia has **not** been measured. A self-test of `scripts/phase2_region_latency_probe.py` in the build container went through a transparent proxy and is not evidence.
- Two inter-region rates were taken from the AWSDataTransfer offer: $0.147/GB from af-south-1 and $0.02/GB from the EU and US East regions.

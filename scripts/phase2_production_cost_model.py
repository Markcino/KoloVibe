"""Phase 2 production cost model (DEC-P2-17 section 7).

Historical AWS research only: superseded for production selection by DEC-P2-19.
The active model is phase2_oci_ovh_cost_model.py. Computes monthly on-demand and 1-year no-upfront reserved costs for the two production options
from the dated AWS Price List extract and the explicit workload assumptions below. It purchases nothing, calls no
AWS account API and is not run by CI. Prices are list prices in USD before tax, credits, discounts or support.

    python scripts/phase2_production_cost_model.py PRICES.json OUTPUT.json
"""
import json
import sys

HOURS = 730  # AWS pricing convention for one month
REGIONS = ["af-south-1", "eu-west-1", "eu-west-3", "eu-central-1", "us-east-1"]

# Explicit, provisional workload assumptions. Replace with #274 measurements before any purchase.
ASSUME = {
    "managers": {"count": 3, "type": "m7i.large", "ebs_gb": 60},   # Swarm manager + host Nginx + cloudflared + RabbitMQ member
    "workers": {"count": 3, "type": "m7i.xlarge", "ebs_gb": 100},  # 12 services x2 replicas, jobs, media worker
    "monitoring": {"count": 1, "type": "m7i.large", "ebs_gb": 200},  # Prometheus, Alertmanager, Grafana, Loki
    "rds": {"type": "db.m8g.large", "storage_gb": 100, "backup_excess_gb": 100},
    "selfpg": {"count": 2, "type": "m7i.large", "ebs_gb": 200, "s3_repo_gb": 400},  # Patroni primary + sync standby
    "nat_gateways": 3,
    "public_ipv4": 6,  # 3 managers (no inbound rules) + 3 NAT gateways
    "ebs_snapshot_gb": 300,
    "egress_internet_gb": 800,  # 300 GB API/web via tunnel + 500 GB media derivatives uploaded to R2
    "nat_processed_gb": 550,  # media uploads to R2 plus image pulls and updates
    "inter_az_gb": 500,  # counted once each way at the regional rate
    "backup_copy_gb": 300,  # monthly cross-region copy of database and configuration backups
    "backup_region_s3_gb": 500,  # independent backup copy held in the second region
    "kms_keys": 6,
}


def monthly(prices, region, option, term):
    p = prices[region]
    a = ASSUME
    rate = "ondemand_hr" if term == "ondemand" else "ri1y_noupfront_hr"
    lines = {}

    def ec2(name, spec):
        lines[name] = spec["count"] * float(p["ec2"][spec["type"]][rate]) * HOURS
        lines[name + " EBS gp3"] = spec["count"] * spec["ebs_gb"] * p["gp3_gb_mo"]

    ec2("Swarm managers", a["managers"])
    ec2("Swarm workers", a["workers"])
    ec2("Monitoring node", a["monitoring"])
    if option == "A_rds":
        lines["RDS PostgreSQL Multi-AZ instance"] = p["rds_multiaz_hr"][a["rds"]["type"]] * HOURS
        lines["RDS Multi-AZ gp3 storage"] = a["rds"]["storage_gb"] * p["rds_multiaz_gp3_gb_mo"]
        lines["RDS backup storage beyond free allocation"] = a["rds"]["backup_excess_gb"] * p["rds_backup_gb_mo"]
    else:
        ec2("PostgreSQL nodes (Patroni)", a["selfpg"])
        lines["pgBackRest repository in S3 (same region)"] = a["selfpg"]["s3_repo_gb"] * p["s3_standard_gb_mo"]
    lines["NAT gateways (hours)"] = a["nat_gateways"] * p["nat_hr"] * HOURS
    lines["NAT data processed"] = a["nat_processed_gb"] * p["nat_gb"]
    lines["Public IPv4 addresses"] = a["public_ipv4"] * p["ipv4_hr"] * HOURS
    lines["EBS snapshots"] = a["ebs_snapshot_gb"] * p["snapshot_gb_mo"]
    billable = max(0, a["egress_internet_gb"] - 100)  # first 100 GB a month are free across the account
    lines["Internet data transfer out"] = billable * p["egress_first_10tb_gb"]
    lines["Inter-AZ data transfer"] = a["inter_az_gb"] * 2 * p["inter_az_gb"]
    lines["Cross-region backup copy transfer"] = a["backup_copy_gb"] * p["inter_region_out_gb"]
    lines["Independent backup copy in second region (S3)"] = a["backup_region_s3_gb"] * p["backup_region_s3_gb_mo"]
    lines["KMS customer managed keys"] = a["kms_keys"] * p["kms_key_mo"]
    lines = {k: round(v, 2) for k, v in lines.items()}
    return lines, round(sum(lines.values()), 2)


def main(prices_path, out_path):
    prices = json.load(open(prices_path))["regions"]
    result = {"assumptions": ASSUME, "hours_per_month": HOURS, "results": {}}
    for region in REGIONS:
        for option in ("A_rds", "B_self_managed"):
            for term in ("ondemand", "ri1y_noupfront"):
                lines, total = monthly(prices, region, option, term)
                result["results"].setdefault(region, {}).setdefault(option, {})[term] = {"lines": lines, "total_usd": total}
    json.dump(result, open(out_path, "w"), indent=1)
    for region in REGIONS:
        r = result["results"][region]
        print(region, {o: {t: r[o][t]["total_usd"] for t in r[o]} for o in r})


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])

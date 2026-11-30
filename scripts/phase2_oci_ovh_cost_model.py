"""Research-only annual model. Missing mandatory inputs NEVER mean zero or PASS.

    python3 scripts/phase2_oci_ovh_cost_model.py INPUT.json OUTPUT.json

OVH advertised 'from' prices remain indicative until a renewal quote is supplied.
Scenario usage and contingency are proposed sensitivities, not measured demand.
No supplier API, purchase, credentials or deployed configuration is used.
"""
import argparse
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
import json


def dec(value):
    number = Decimal(str(value))
    if not number.is_finite() or number < 0:
        raise ValueError("Costs and quantities must be finite and non-negative")
    return number


def money(value):
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def request_units(requests, free, unit):
    return (max(Decimal(0), dec(requests) - dec(free)) / dec(unit)).to_integral_value(rounding=ROUND_CEILING)


def cost_group(inputs):
    """Keep every unresolved amount visible; sum only the explicitly priced lines."""
    known = {label: money(dec(amount)) for label, amount in inputs.items() if amount is not None}
    return {"known_lines_usd": known, "known_total_usd": money(sum((dec(v) for v in known.values()), Decimal(0))),
            "unpriced_lines": [label for label, amount in inputs.items() if amount is None]}


def calculate(data):
    # DEC-P2-20 separates staging from the production ceiling AND contingency base.
    release_recurring = cost_group(data["release_assurance_recurring_inputs_usd"])
    release_once = cost_group(data["release_assurance_one_time_inputs_usd"])
    release_known = {**release_recurring["known_lines_usd"], **release_once["known_lines_usd"]}
    included_release = sum((dec(v) for k, v in release_known.items()
                            if k in data["release_lines_in_production_planning"]), Decimal(0))
    other_release = sum((dec(v) for k, v in release_known.items()
                         if k not in data["release_lines_in_production_planning"]), Decimal(0))
    staging_input = data["separately_funded_staging"]
    staging = cost_group({"AWS staging reported monthly base annualized":
                         money(dec(staging_input["monthly_base_usd"]) * dec(staging_input["months"])),
                         **staging_input["additional_annual_inputs_usd"]})
    staging["funding_reference"] = staging_input["funding_reference"]
    release_missing = release_recurring["unpriced_lines"] + release_once["unpriced_lines"]
    results = {}
    for name, spec in data["scenarios"].items():
        recurring = {
            "Production compute including local storage and one IPv4 per VPS (indicative)":
                sum((dec(data["ovh_monthly"][plan]) for plan in spec["plans"]), Decimal(0)) * 12,
            "Cloudflare R2 Standard media storage":
                max(Decimal(0), dec(spec["media_gb"]) - dec(data["r2_free_gb"])).to_integral_value(rounding=ROUND_CEILING)
                * dec(data["r2_storage_gb_month"]) * 12,
            "Cloudflare R2 Class A operations": request_units(spec["r2_a"], data["r2_free_a"], 1000000)
                * dec(data["r2_class_a_million"]) * 12,
            "Cloudflare R2 Class B operations": request_units(spec["r2_b"], data["r2_free_b"], 1000000)
                * dec(data["r2_class_b_million"]) * 12,
            # Conservatively do not claim the OCI free storage allowance for the backup account.
            "Independent OCI Standard encrypted backup storage": dec(spec["backup_gb"])
                * dec(data["oci_backup_gb_month"]) * 12,
            "OCI backup requests above 50000 monthly": request_units(spec["backup_requests"], 50000, 10000)
                * dec(data["oci_backup_requests_per_10000"]) * 12,
            "PostgreSQL and RabbitMQ license fees; resources included in hosts": Decimal(0),
            "FFmpeg license fees; processing resources included in hosts": Decimal(0),
            "Self-hosted telemetry software license; resources included in hosts": Decimal(0),
            "Baseline provider network transfer within included allowances": Decimal(0),
        }
        once = {}
        missing = []
        for key, destination in [("production_recurring_inputs_usd", recurring), ("production_one_time_inputs_usd", once)]:
            for label, amount in data[key].items():
                if amount is None:
                    missing.append(label)
                else:
                    destination[label] = dec(amount)
        recurring = {k: money(v) for k, v in recurring.items()}
        once = {k: money(v) for k, v in once.items()}
        subtotal = sum((dec(v) for v in [*recurring.values(), *once.values()]), Decimal(0)) + included_release
        contingency = subtotal * dec(data["contingency_fraction_proposed"])
        first_year = subtotal + dec(money(contingency))
        ceiling = min(dec(spec["ceiling"]), dec(data["annual_production_ceiling"]))
        residual = ceiling - first_year
        indicative = data["ovh_price_status"] != "VERIFIED_RENEWAL_QUOTE"
        status = "OVER_BUDGET" if residual < 0 else "BLOCKED" if missing or indicative else "WITHIN_COST_CEILING_ONLY"
        results[name] = {
            "ceiling_usd": money(ceiling), "plans": spec["plans"],
            "annual_recurring_lines_usd": recurring, "one_time_lines_usd": once,
            "known_annual_recurring_usd": money(sum((dec(v) for v in recurring.values()), Decimal(0))),
            "known_one_time_usd": money(sum((dec(v) for v in once.values()), Decimal(0))),
            "known_release_costs_in_production_planning_usd": money(included_release),
            "known_production_contingency_base_usd": money(subtotal),
            "contingency_on_known_costs_only_usd": money(contingency),
            "known_first_year_with_contingency_usd": money(first_year),
            "remaining_for_unpriced_costs_and_their_contingency_usd": money(residual),
            "unpriced_mandatory_lines": missing, "quote_indicative": indicative, "budget_status": status,
            "overall_project_known_first_year_exposure_usd": money(first_year + dec(staging["known_total_usd"]) + other_release),
            "overall_project_exposure_status": "PARTIAL_UNPRICED" if missing or release_missing or staging["unpriced_lines"] else "KNOWN_COSTS_ONLY",
            "limit": "Not an all-in total or architecture acceptance. Production excludes separately funded staging; mandatory unpriced production/release costs and renewal evidence remain."
        }
    return {"as_of": data["as_of"], "decision_reference": data["decision_reference"], "currency": "USD",
            "separately_funded_staging": staging,
            "release_and_assurance": {"recurring": release_recurring, "one_time": release_once,
                                      "known_included_in_production_planning_usd": money(included_release),
                                      "known_requiring_separate_project_funding_usd": money(other_release),
                                      "unpriced_requiring_separate_project_funding": release_missing,
                                      "funding_status": data["release_project_funding_status"]},
            "scenarios": results}


def oci_gross_hosting(extract):
    """No discount/free-capacity dependency; separate CPU, memory and boot/block costs."""
    rates = {}
    for item in extract["items"]:
        usd = next(currency for currency in item["currencyCodeLocalizations"] if currency["currencyCode"] == "USD")
        rates[item["partNumber"]] = max(dec(price["value"]) for price in usd["prices"] if price["model"] == "PAY_AS_YOU_GO")
    candidates = {
        "A1 small paid fallback": ("B93297", "B93298", 4, 24, 200),
        "A1 original targets": ("B93297", "B93298", 12, 32, 280),
        "A1 three managers": ("B93297", "B93298", 6, 24, 300),
        "E4 original targets": ("B93113", "B93114", 6, 32, 280),
        "X9 original targets": ("B94176", "B94177", 6, 32, 280),
        "E4 small x86 fallback": ("B93113", "B93114", 2, 24, 200),
    }
    result = {}
    for name, (cpu_sku, memory_sku, ocpus, ram, disk) in candidates.items():
        compute = (dec(ocpus) * rates[cpu_sku] + dec(ram) * rates[memory_sku]) * 8760
        storage = dec(disk) * (rates["B91961"] + 10 * rates["B91962"]) * 12
        result[name] = {"aggregate_ocpus": ocpus, "aggregate_memory_gb": ram, "boot_and_block_gb": disk,
                        "annual_compute_usd": money(compute), "annual_storage_usd": money(storage),
                        "annual_hosting_usd": money(compute + storage),
                        "limit": "Gross PAYG; no free allowance; excludes other project costs and proves no capacity"}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs")
    parser.add_argument("output")
    parser.add_argument("--oci-prices", help="Saved official OCI SKU extract for gross fallback sensitivities")
    args = parser.parse_args()
    with open(args.inputs, encoding="utf-8") as handle:
        result = calculate(json.load(handle))
    if args.oci_prices:
        with open(args.oci_prices, encoding="utf-8") as handle:
            result["oci_gross_hosting"] = oci_gross_hosting(json.load(handle))
    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
        handle.write("\n")
    for name, scenario in result["scenarios"].items():
        print(name, scenario["budget_status"], scenario["known_first_year_with_contingency_usd"],
              "residual", scenario["remaining_for_unpriced_costs_and_their_contingency_usd"])


if __name__ == "__main__":
    main()

"""Phase 2 provider/region path probe (DEC-P2-19; historical AWS opt-in).

Run from Liberia, on each mobile and fixed network that KoloVibe users are expected to use. It opens a TCP
connection and a verified TLS handshake to public OCI regional APIs and OVH Object Storage endpoints.
It needs no account or credentials, sends no API request and changes nothing. CI does not run live probes.

    python scripts/phase2_region_latency_probe.py --network "Orange 4G Monrovia" OUTPUT.json

The result approximates the direct path from that network to the region. With Cloudflare in front, users reach an
edge selected by routing and the origin leg runs from Cloudflare to the region, so this probe is evidence
for the region choice, not a measurement of production latency. Run it on a network with no proxy or VPN: a
transparent proxy answers the TCP connection itself, so connect times then describe the proxy, not the region (a
self-test from the cloud build container showed exactly that and is not evidence).
"""
import argparse
import json
import platform
import socket
import ssl
import statistics
import time

REGIONS = ["af-south-1", "eu-west-1", "eu-west-2", "eu-west-3", "eu-central-1", "eu-south-2", "us-east-1"]
OCI_REGIONS = ["eu-marseille-1", "eu-paris-1", "uk-london-1", "eu-frankfurt-1", "af-johannesburg-1"]
# Regional API/storage paths are proxies for geography, not a VPS, AZ, capacity or application test.
# Official endpoint references are recorded in docs/evidence/phase2-2026-11-30-oci-ovh/README.md.
ENDPOINTS = {
    "oci": {region: f"iaas.{region}.oraclecloud.com" for region in OCI_REGIONS},
    "ovh": {"Gravelines": "s3.gra.io.cloud.ovh.net", "Strasbourg": "s3.sbg.io.cloud.ovh.net"},
    "aws": {region: f"ec2.{region}.amazonaws.com" for region in REGIONS},
}


def probe(host, timeout):
    context = ssl.create_default_context()
    started = time.perf_counter()
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    resolved = time.perf_counter()
    last_error = None
    for family, socktype, proto, _, address in addresses:
        raw = socket.socket(family, socktype, proto)
        raw.settimeout(timeout)
        try:
            start = time.perf_counter()
            raw.connect(address)
            break
        except OSError as error:
            raw.close()
            last_error = error
    else:
        raise last_error or OSError("DNS returned no addresses")
    with raw:
        connected = time.perf_counter()
        with context.wrap_socket(raw, server_hostname=host):
            handshake = time.perf_counter()
    return {"dns_ms": (resolved - started) * 1000, "tcp_ms": (connected - start) * 1000,
            "tls_ready_ms": (handshake - start) * 1000, "ip": address[0], "family": family,
            "total_ms": (handshake - started) * 1000}


def positive(value):
    result = int(value)
    if result < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return result


def summarize(samples):
    successful = [sample for sample in samples if "error" not in sample]
    result = {"attempted": len(samples), "successful": len(successful), "errors": len(samples) - len(successful)}
    for field in ["dns_ms", "tcp_ms", "tls_ready_ms", "total_ms"]:
        values = sorted(sample[field] for sample in successful)
        if values:
            result[field + "_median"] = round(statistics.median(values), 1)
            result[field + "_p90"] = round(values[int(0.9 * (len(values) - 1))], 1)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output")
    parser.add_argument("--network", required=True, help="network and place, for example 'Lonestar MTN 4G Monrovia'")
    parser.add_argument("--samples", type=positive, default=20)
    parser.add_argument("--providers", nargs="+", choices=ENDPOINTS, default=["oci", "ovh"])
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args()
    if not 0 < args.timeout < float("inf"):
        parser.error("--timeout must be finite and positive")
    report = {"generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "network": args.network,
              "platform": platform.platform(), "samples": args.samples, "regions": {},
              "limitation": "API/storage path only; source geography self-reported; not application latency, capacity or legal evidence"}
    for provider in dict.fromkeys(args.providers):
        for region, host in ENDPOINTS[provider].items():
            samples = []
            for _ in range(args.samples):
                sample = {"utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                try:
                    sample.update(probe(host, args.timeout))
                except OSError as error:
                    sample["error"] = type(error).__name__
                samples.append(sample)
                time.sleep(0.5)
            summary = {"host": host, "provider": provider, **summarize(samples), "raw_samples": samples}
            report["regions"][f"{provider}:{region}"] = summary
            print(provider, region, {k: v for k, v in summary.items() if k != "raw_samples"})
    with open(args.output, "w") as handle:
        json.dump(report, handle, indent=2)


if __name__ == "__main__":
    main()

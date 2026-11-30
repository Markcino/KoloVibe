"""Phase 2 region latency probe (DEC-P2-17 section 7).

Run from Liberia, on each mobile and fixed network that KoloVibe users are expected to use. It opens a TCP
connection and a TLS handshake to the public AWS regional EC2 API endpoint of each candidate region and records the
times. It needs no AWS account or credentials, sends no API request and changes nothing. CI does not run it.

    python scripts/phase2_region_latency_probe.py --network "Orange 4G Monrovia" OUTPUT.json

The result approximates the direct path from that network to the region. With Cloudflare in front, users reach the
Cloudflare Monrovia location first and the origin leg runs from Cloudflare to the region, so this probe is evidence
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


def probe(host, timeout):
    start = time.perf_counter()
    with socket.create_connection((host, 443), timeout=timeout) as raw:
        connected = time.perf_counter()
        context = ssl.create_default_context()
        with context.wrap_socket(raw, server_hostname=host):
            handshake = time.perf_counter()
    return (connected - start) * 1000, (handshake - start) * 1000


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output")
    parser.add_argument("--network", required=True, help="network and place, for example 'Lonestar MTN 4G Monrovia'")
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args()
    report = {"generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "network": args.network,
              "platform": platform.platform(), "samples": args.samples, "regions": {}}
    for region in REGIONS:
        host = f"ec2.{region}.amazonaws.com"
        tcp, tls, errors = [], [], 0
        for _ in range(args.samples):
            try:
                connect_ms, handshake_ms = probe(host, args.timeout)
                tcp.append(connect_ms)
                tls.append(handshake_ms)
            except OSError:
                errors += 1
            time.sleep(0.5)
        summary = {"host": host, "errors": errors}
        if tcp:
            tcp.sort()
            tls.sort()
            summary.update({"tcp_connect_ms_median": round(statistics.median(tcp), 1),
                            "tcp_connect_ms_p90": round(tcp[int(0.9 * (len(tcp) - 1))], 1),
                            "tls_ready_ms_median": round(statistics.median(tls), 1)})
        report["regions"][region] = summary
        print(region, summary)
    with open(args.output, "w") as handle:
        json.dump(report, handle, indent=2)


if __name__ == "__main__":
    main()

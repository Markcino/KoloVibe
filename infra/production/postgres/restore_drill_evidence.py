"""Write the restore drill's timed JSON evidence from the verification output (called by restore_drill.sh).

    python3 restore_drill_evidence.py EVIDENCE TARGET T0 T1 T2 T3 < verification-output

The verification output is `psql -X -q -A -t -F '|'` of restore_drill_verify.sql: one `check|PASS, FAIL or INFO|detail`
row per check. D-10 (local control test, 20 December 2026): without `-q`, psql printed its `\\pset` confirmations among the
rows and the old inline parser crashed (`KeyError: 'result'`) after the restore had already run. Any line that is not
a well-formed check row is now recorded as a FAILED `unparsed_output` check instead of crashing or being ignored, so
the evidence is always written and never silently PASSes.
"""

import json
import sys

RTO_TARGET_SECONDS = 4 * 3600
NOTE = ("Drill on an isolated copy. RPO is assessed by the operator from latest_outbox_* versus the target time and "
        "the archive-freshness alert history; a PASS here is one drill's evidence, not production acceptance.")


def parse(results):
    """[{check, result, detail}] from the verification output; malformed lines become FAIL rows."""
    checks, unparsed = [], []
    for line in results.splitlines():
        if not line.strip():
            continue
        fields = line.split("|", 2)
        if len(fields) == 3 and fields[0].strip() and fields[1] in ("PASS", "FAIL", "INFO"):
            checks.append(dict(zip(("check", "result", "detail"), fields)))
        else:
            unparsed.append(line[:200])
    if unparsed:
        checks.append({"check": "unparsed_output", "result": "FAIL", "detail": " / ".join(unparsed)[:1000]})
    if not any(check["result"] in ("PASS", "FAIL") for check in checks):
        checks.append({"check": "no_output", "result": "FAIL", "detail": "the verification printed no pass or fail rows"})
    return checks


def evidence(target, t0, t1, t2, t3, results):
    checks = parse(results)
    failed = [c["check"] for c in checks if c["result"] == "FAIL"]
    return {
        "drill": "kolovibe-pitr", "target_time": target,
        "seconds": {"restore_fetch": t1 - t0, "wal_replay_and_promote": t2 - t1, "verification": t3 - t2,
                    "total": t3 - t0},
        "rto_target_seconds": RTO_TARGET_SECONDS, "within_rto_target": (t3 - t0) <= RTO_TARGET_SECONDS,
        "checks": checks, "result": "FAIL" if failed else "PASS",
        "note": NOTE,
    }


def main(argv=None, stdin=sys.stdin):
    argv = sys.argv[1:] if argv is None else argv
    path, target, *times = argv
    document = evidence(target, *map(int, times), stdin.read())
    with open(path, "w") as handle:
        handle.write(json.dumps(document, indent=2) + "\n")
    print(json.dumps({k: document[k] for k in ("result", "seconds", "within_rto_target")}))
    return 1 if document["result"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())

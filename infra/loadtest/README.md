# Load and soak tests (k6) — OPS-28, #160, T3_92

**Status:** scripts only. **NOT RUN** against any environment. No result in this folder is evidence of capacity,
and synthetic results are never production acceptance. The DEC-P2-20 sizing and the 25% headroom target stay
unmeasured until a run on representative hardware is recorded under an approved test plan.

| Script | Journeys | Writes data |
| --- | --- | --- |
| `read-journeys.js` | Feed (recent with one cursor page, trending), video detail, creator search; signed-in comment reads only when `KOLOVIBE_LOADTEST_TOKENS_FILE` is set | No |
| `write-journeys.js` | Watch session, like and unlike, comment (engagement fan-out through RabbitMQ) | Yes: local or disposable only |
| `soak.js` | 90% reads (signed-in comment reads with writes on), 10% writes (writes optional), hours long | Only with `KOLOVIBE_LOADTEST_ALLOW_WRITES=yes` |

Not covered yet: upload and transcode (needs signed R2 uploads and a disposable bucket), payments sandbox (money
capabilities stay behind closed flags), and N-1 node tests (a cluster operation, not a k6 script).

## Safety rules (enforced by `lib/config.js`)

- The target comes only from `KOLOVIBE_LOADTEST_BASE_URL`; no host is written in any script.
- The run refuses to start unless `KOLOVIBE_LOADTEST_CONFIRM_HOST` repeats the target host and
  `KOLOVIBE_LOADTEST_ENVIRONMENT` is `local`, `disposable` or `approved-test`. `production` is never accepted.
- `approved-test` also needs `KOLOVIBE_LOADTEST_PLAN_REF`, the approved plan that allows the run.
- Non-local targets must use HTTPS. Write journeys run only against `local` or `disposable`.
- Test-account bearer tokens are read from `KOLOVIBE_LOADTEST_TOKENS_FILE`, a file outside the repository, one per
  line, and are never logged.

## Thresholds

The pass criteria are the SLO defaults from `infra/observability/rules/thresholds.yaml`: p95 below 1000 ms and an
error ratio below 0.1%. Override with `KOLOVIBE_LOADTEST_P95_MS` and `KOLOVIBE_LOADTEST_MAX_ERROR_RATE` for an
experiment, and record what was used. Arrival rates and durations (`KOLOVIBE_LOADTEST_RATE`, `_HOLD`, `_RAMP`,
`_VUS`, `_MAX_VUS`) default to deliberately small values; the representative profile is an input of the test plan.

## Example (disposable environment)

```
KOLOVIBE_LOADTEST_BASE_URL=https://<disposable host> \
KOLOVIBE_LOADTEST_CONFIRM_HOST=<disposable host> \
KOLOVIBE_LOADTEST_ENVIRONMENT=disposable \
k6 run --summary-export=read-summary.json infra/loadtest/read-journeys.js
```

Record with each run: the commit, image digests, node sizes, the environment variables above (without tokens),
the k6 summary and the Grafana panels for the same window.

`scripts/test_loadtest.py` checks the safety rules statically and, when Node.js is installed, parses every script.

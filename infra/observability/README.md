# Observability — production collector, alert rules and SLOs (OPS-20, OPS-21, OPS-22)

**Status, 19 December 2026:** configuration as code, **NOT DEPLOYED and NOT RUN**. No Alloy binary, `promtool` or
`mimirtool` was available where this was written, so the Alloy syntax and the PromQL are checked only by
`scripts/test_observability.py` and `scripts/test_alert_rules.py` (structure, secrets, redaction, rendering), not by
the tools themselves. Check them with the Alloy CLI (`alloy fmt`, then a run on a disposable node) and `mimirtool rules check` before
the first deployment, and record the results.

Destination: **Grafana Cloud Free** for production (DEC-P2-29). AWS staging keeps CloudWatch and SNS and is not
changed by anything here.

| Path | What it is |
| --- | --- |
| `alloy/node.alloy` | Per-node collector (Swarm global): host and container metrics, the backup textfile metrics, and SLI counters derived **locally** from the services' access and signal lines |
| `alloy/cluster.alloy` | One replica: PostgreSQL primary and standby, RabbitMQ (per-queue depth including dead letters), in-cluster TLS and health probes |
| `alloy/modules/logs-shipping.alloy` | **Off by default.** Log shipping with a second redaction layer |
| `alloy/modules/traces.alloy` | **Off by default.** OTLP receiver with attribute redaction |
| `stack.yml` | Swarm stack for the two collectors (metrics only) |
| `stack.logs.yml`, `stack.traces.yml` | Overrides that turn logs or traces on; they refuse to deploy without the #136 clearance reference |
| `rules/thresholds.yaml` | Every alert threshold and SLO target, with its decision class and justification |
| `rules/alerts.source.yaml` | Recording and alert rules with `<< >>` placeholders |
| `rules/rendered/kolovibe-rules.yaml` | Generated rules for the Grafana Cloud ruler (`scripts/render_alert_rules.py`; CI checks it is current) |
| `grafana/alerting/` | Contact points and notification policy (placeholders only) |
| `synthetic/checks.yaml` | External uptime and TLS checks for Grafana Synthetic Monitoring |

Runbooks: [incident response](../../docs/operations/Production_Incident_Response_Runbook.md) (every alert has a
section) and the [on-call and escalation template](../../docs/operations/Production_On_Call_Escalation_Template.md).

## Privacy defaults (DEC-P2-29)

- **Metrics only by default.** Production log shipping stays off until qualified privacy counsel confirms the
  cross-border transfer under #136 (EA-03). Traces are held to the same condition because spans carry request data.
- The error-rate and latency SLIs do not need log shipping: `node.alloy` reads the container logs on the node and
  turns `kolovibe.access` lines into counters and a latency histogram labelled only by `service` and
  `status_class`. That pipeline has `forward_to = []`, so no line leaves the node. Whether derived request counts
  are personal data is for the privacy reviewer to confirm; they carry no identifier, route, address or user.
- When log shipping is approved, every line passes a second redaction (bearer tokens, JWTs, credential `key=value`
  pairs including JSON-quoted ones, e-mail addresses, E.164 phone numbers, card-like numbers, IPv4 addresses and
  opaque strings) before `loki.write`. The services already redact (`services/staging_runtime/telemetry.py`); this
  layer catches anything that bypasses the formatter. The 32-hex request id is kept for correlation.

## Secrets and owner values

Every endpoint, account id, token and DSN is an external Swarm secret created by the owner with `printf '%s'`
(Alloy cannot trim a secret value). Nothing real is in this repository.

| Swarm secret | Used by | Content |
| --- | --- | --- |
| `kolovibe_grafana_metrics_url`, `_user`, `_token` | both collectors | Prometheus remote-write URL, instance id, `metrics:write` token |
| `kolovibe_alloy_pg_primary_dsn`, `_standby_dsn` | alloy-cluster | DSN of a `pg_monitor`-only login, `sslmode=verify-full` |
| `kolovibe_grafana_logs_url`, `_user`, `_token` | logs override only | Loki push URL, user id, `logs:write` token |
| `kolovibe_grafana_otlp_url`, `_user`, `_token` | traces override only | OTLP gateway URL, instance id, `traces:write` token |

Stack variables (owner values): `KOLOVIBE_ALLOY_IMAGE` (digest-pinned), `KOLOVIBE_CLUSTER_LABEL`,
`KOLOVIBE_STACK_NAMESPACE`, `KOLOVIBE_RABBITMQ_TASKS_DNS`, `KOLOVIBE_PROBE_EDGE_URL`, `KOLOVIBE_PROBE_ORIGIN_URL`,
`KOLOVIBE_INTERNAL_NETWORK`, optional `KOLOVIBE_TEXTFILE_DIR`.

Dependencies outside this folder (not done here): the RabbitMQ `rabbitmq_prometheus` plugin enabled on port 15692;
a `pg_monitor` login (OPS-07); the backup job writing `kolovibe_backup_last_success_timestamp_seconds` and
`kolovibe_wal_archive_last_success_timestamp_seconds` to the textfile directory (OPS-08). Until that job exists the
backup and WAL alerts fire on absence, which is the true state.

## Series budget (free tier: 10k active series)

Every scrape keeps an explicit metric allow-list and drops instance, image and container-id labels. Estimate for
three nodes, nine services and about 40 queues: host about 3 x 120, containers about 3 x 30 x 4, SLI counters and
histogram about 9 x 5 x 13, PostgreSQL about 2 x 40, RabbitMQ about 3 x 30 + 40 x 3, probes about 10: roughly
1,500 series. This is an estimate, not a measurement; check `grafanacloud_instance_active_series` after deployment.

## SLOs

| SLO | Target | SLI | Decision |
| --- | --- | --- | --- |
| Availability | 99.9% over 30 days | Gateway non-5xx responses / all responses | Target: owner (DEC-P2-20, unproven). Window: delegated |
| Latency | 95% of Gateway requests within 1000 ms | Histogram bucket `le="1000"` / count | Delegated technical defaults, to be refined by the k6 baseline |

Alerting uses the multi-window, multi-burn-rate method (page at 14.4x over 1 h and 6x over 6 h; ticket at 3x over
1 day and 1x over 3 days). An in-cluster probe cannot see a whole-cluster outage, so the external synthetic check
and the "collector silent" alert cover that case.

## Thresholds

`rules/thresholds.yaml` classifies every value:

- **owner-target** — already set by the owner (99.9%, three nodes, three broker members; DEC-P2-20);
- **delegated-technical** — a default chosen under the delegated technical-decision rule, with its justification in
  the file; provisional until the owner or the readiness review (#164) confirms or replaces it;
- **owner-required** — the audit-backlog and stalled-media thresholds, which `signals.py` already reserves to the
  owner with no default. Those two rules are not rendered until an owner value is set.

To change a value: set `owner_value` and `owner_ref`, run `python3 scripts/render_alert_rules.py`, commit both.

## Still open (owner decisions, not invented here)

- Grafana Cloud account and stack, the tokens, and the probe locations.
- The on-call contacts (three or fewer), response targets and escalation steps (DOC-019).
- Confirmation or replacement of the delegated defaults.
- The #136 privacy clearance for logs and traces.
- A received and acknowledged synthetic page (OPS-22 evidence).

## History

- 27 November 2026: read-only alert signals for audit backlog, stalled media and the media queue (`signals.py`).
- 12 December 2026: redacted JSON logs and request correlation (#145).
- 13 December 2026: DEC-P2-29 chose Grafana Cloud Free for production.
- 19 December 2026: this collector, rule and runbook set (proposed, not deployed).

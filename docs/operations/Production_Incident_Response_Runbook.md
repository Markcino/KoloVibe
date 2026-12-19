# Production incident response runbook (DOC-019, OPS-22)

**Status:** PROPOSED, 19 December 2026. Not exercised. No production environment exists, so no alert has fired, no
page has been received and no incident has been run with this procedure. A received and acknowledged synthetic page
(OPS-22) is still required evidence before production go-live.

**Scope.** Production on OVHcloud Option B (DEC-P2-20) with Grafana Cloud Free for metrics, alerts, synthetic checks
and on-call (DEC-P2-29). AWS staging keeps CloudWatch and SNS and is not covered here.

**What this runbook does not do.** It names no responder (see the
[on-call and escalation template](Production_On_Call_Escalation_Template.md)), authorizes no production change, no
destructive data operation, no failover and no data restore. Each of those still needs the approval this runbook
points to. It does not replace the disaster-recovery runbook (OPS-10, not yet written) or the PostgreSQL failover
procedure (OPS-07, not yet written).

Related configuration: [`infra/observability/`](../../infra/observability/README.md) (collector, rules, thresholds).

## 1. Severities

| Severity | Meaning | Examples | First response | Who is told |
| --- | --- | --- | --- | --- |
| SEV1 | Users cannot use the app, or data, money records or security are at risk now | Gateway error-budget page, edge and external uptime failing, PostgreSQL primary down, WAL archiving stopped, credential compromise | Acknowledge within the owner-set page target; start an incident channel; incident lead named | Primary on-call, then escalation path; the owner always |
| SEV2 | A core journey is degraded or a protection is lost, with no data at risk yet | Latency budget page, queue without consumers, one broker member down, standby lag critical, backup too old | Acknowledge within the owner-set page target | Primary on-call |
| SEV3 | Degradation users barely notice, or an early warning | Warning alerts: dead letters, disk low, certificate expiring, slow budget burn | Next working day | Ticket queue |
| SEV4 | No user impact; housekeeping | Collector restarts, single OOM of a job | Backlog | Ticket queue |

Alert severity maps to incident severity as follows: `critical` starts at SEV2 and the incident lead raises it to
SEV1 if the SEV1 definition is met; `warning` starts at SEV3. Anyone may raise a severity; only the incident lead
lowers it.

The acknowledgement and resolution targets are owner decisions and are recorded in the
[escalation template](Production_On_Call_Escalation_Template.md#2-response-targets). Do not invent them in an
incident.

## 2. Roles for a team of three or fewer

| Role | Responsibility | Default holder |
| --- | --- | --- |
| Incident lead | Owns the incident: severity, decisions, when to escalate, when to close | The primary on-call who acknowledged |
| Operator | Runs commands, one change at a time, and records each in the timeline | The incident lead in a one-person response; otherwise the secondary |
| Communications | Status updates to the owner, support and, for SEV1, users | The owner, or the incident lead if the owner is the operator |

One person may hold all three roles. The incident lead hands over explicitly ("you are incident lead now") and
records the handover in the timeline.

## 3. Procedure

1. **Acknowledge** the page in Grafana Cloud OnCall or by replying to the alert e-mail, so escalation stops.
2. **Open the incident record**: a GitHub issue titled `INC-<yyyy-mm-dd>-<n>: <alert or symptom>` with the label
   `incident`, using the [record template](#6-incident-record-template). Never paste tokens, passwords, personal data,
   private message bodies or raw logs that contain them into the issue (DEC-P2-29 conditions).
3. **Assess**: which alert, since when, which journeys (read the SLO dashboards), whether data, money records or
   security may be affected. Set the severity.
4. **Stabilise before diagnosing.** Prefer reversible actions, in this order:
   1. Roll back the last release with the reviewed rollback procedure (dry run first). A rollback across a
      non-reversible migration needs the owner.
   2. Scale a failing worker to zero (`docker service scale <stack>_<name>=0`) if it is damaging data or
      flooding a queue. Scaling never deletes anything.
   3. Close a feature flag. Money and advertising capabilities stay behind closed flags anyway.
   4. Anything destructive (deleting messages, purging a queue, dropping data, a database failover, a restore)
      needs an approved operations plan and the owner's explicit approval in the incident record. Not in this runbook.
5. **Communicate** at the cadence in section 4.
6. **Resolve** when the alert has cleared, the SLIs are back within target for at least 30 minutes, and no
   temporary mitigation is left that someone must remember. Record what is left as follow-up issues.
7. **Review** within five working days for SEV1 and SEV2 (section 7).

## 4. Status communication

| Severity | Internal update | User-facing note |
| --- | --- | --- |
| SEV1 | Every 30 minutes, and at every change of state | In-app or store-listing notice only with owner approval; there is no public website |
| SEV2 | Every hour | Only if the owner decides |
| SEV3, SEV4 | In the ticket | None |

Update template:

```
[INC-<id>] <SEV> <investigating | identified | mitigated | resolved>
Impact: <who and which journeys, in numbers where possible>
Since: <UTC start>   Next update: <UTC time>
Doing now: <one line>
Needs: <decision or help needed, or "nothing">
```

Personal-data breach: if user data may have been exposed, the owner and the privacy reviewer are told at once,
because notification duties may have deadlines. Do not decide in the incident whether a duty applies; record the
facts and the times.

## 5. Evidence capture

Record, in the incident issue, as you go:

- the UTC time of each observation, decision and command (the timeline);
- alert names and the Grafana panel links, not screenshots of personal data;
- the release (image digest and commit) running before and after any change;
- the exact commands run, without secret values;
- request ids (`X-Request-ID`) of sample failing requests, which are labels and not personal data.

Grafana Cloud Free keeps metrics and logs for 14 days (DEC-P2-29). Export what the review needs before then.
Audit records stay in the Audit service and are not replaced by Grafana data.

## 6. Incident record template

```
## Summary
<one paragraph: what happened, impact, duration>

## Severity and roles
Severity: <SEV>   Incident lead: <name>   Operator: <name>   Communications: <name>

## Timeline (UTC)
| Time | Event |
| --- | --- |

## Impact
Journeys affected, error budget consumed, data or money records affected (yes/no, with evidence).

## Actions taken
Each with time, command or change, result.

## Follow-up
- [ ] <issue link>
```

## 7. Post-incident review template

```
## What happened
## How it was detected (alert, user report, chance) and how long that took
## What went well
## What was hard
## Root causes and contributing factors (no blame; systems and decisions, not people)
## Actions (each an issue with an owner and a date)
## Changes to alerts, thresholds or this runbook
```

Threshold changes go through `infra/observability/rules/thresholds.yaml` (`owner_value` and `owner_ref`) and the
renderer, never by editing rules in Grafana by hand.

## 8. Alert reference

Every alert rule links to its section below. "Check" lists the first read-only checks; "Act" lists the reversible
mitigations. Anything else follows section 3, step 4.

### KoloVibeGatewayErrorBudgetBurn
Gateway 5xx ratio is burning the 99.9% availability budget at 14.4x (1 h) or 6x (6 h). **Check:** which services
return 5xx (`kolovibe:service_errors:ratio_rate10m`); the last deploy time; PostgreSQL and broker alerts.
**Act:** roll back a recent release; scale out a saturated service within its node budget. SEV1 if most requests fail.

### KoloVibeGatewayErrorBudgetBurnSlow
A steady budget burn at 3x (1 day) or 1x (3 days). **Check:** the services and routes with errors over the last day.
**Act:** open a defect; no page.

### KoloVibeGatewayLatencyBudgetBurn
More than the allowed share of Gateway requests exceed the latency threshold. **Check:** per-service p95; node CPU
and memory pressure; PostgreSQL connections; broker alarms. **Act:** roll back; reduce load from a misbehaving job.

### KoloVibeServiceErrorRatioHigh
One service returns more than the configured share of 5xx. **Check:** its container restarts and OOM events; its
dependencies. **Act:** roll back that service.

### KoloVibeServiceLatencyHigh
One service's p95 is above the warning threshold. **Check:** CPU throttling against its limit, database time.

### KoloVibeAuthRefusalSpike
4xx (including 401 and 403) above the configured share of Gateway traffic. **Check:** whether it follows a mobile
release (client bug) or comes from many accounts (credential stuffing). **Act:** for abuse, involve the security
owner; rate limits are in Nginx and Cloudflare, changed only by an approved change.

### KoloVibeEdgeProbeFailing
The in-cluster probe through Cloudflare fails. **Check:** the Cloudflare status page, the tunnel (`cloudflared`)
service, host Nginx, the Gateway service. Compare with the external synthetic check.

### KoloVibeExternalUptimeFailing
Grafana Synthetic Monitoring cannot reach the API from outside. If the collector is also silent, assume a provider or
whole-cluster outage: SEV1. **Check:** the provider status page, whether any node answers SSH. **Act:** the DR
runbook (OPS-10) once it exists; until then, the owner decides.

### KoloVibeCollectorSilent
No metrics from `alloy-cluster` for 10 minutes. Every other alert is blind. **Check:** `docker service ps
<observability stack>_alloy-cluster`, the manager node, outbound HTTPS to Grafana Cloud, token expiry.

### KoloVibeNodeCollectorMissing
Fewer node collectors than nodes. **Check:** `docker node ls`, then the `alloy-node` task on the missing node.

### KoloVibeQueueBacklog
Ready messages above the threshold for 15 minutes. **Check:** consumer count and worker CPU; a dependency the worker
waits on. **Act:** scale the worker within its budget. Never purge a queue.

### KoloVibeQueueWithoutConsumers
Messages and no consumer. **Check:** the worker service's tasks and logs. **Act:** restart or roll back the worker.

### KoloVibeDeadLetters
A `<queue>.deadletter` queue holds messages (DEC-P2-21). **Check:** the sanitized dead-letter records with the
reviewed dead-letter tooling. **Act:** replay or discard only under an approved plan. SEV3.

### KoloVibeBrokerResourceAlarm
A RabbitMQ memory, disk or file-descriptor alarm blocks publishers. SEV1 if publishes fail. **Check:** which member,
queue sizes, disk. **Act:** free disk that is not broker data; scale consumers.

### KoloVibeBrokerMemberDown
Fewer broker members answer than expected. Quorum queues survive one loss of three. **Check:** the member's node and
container. A second loss stops the quorum queues: SEV1.

### KoloVibePostgresDown
The monitor role cannot reach a PostgreSQL server. **Check:** the host, the service, disk space, and whether the
other server is still primary. **Do not fail over** without the OPS-07 fencing procedure and the owner's approval.

### KoloVibeReplicationLagWarning
Standby lag above the warning threshold. **Check:** write volume, network between nodes, standby I/O.

### KoloVibeReplicationLagCritical
Standby lag threatens the RPO. **Check:** as above. Record the lag in the incident: it bounds the data a failover
would lose.

### KoloVibeWalArchiveStaleWarning
No WAL archived off-site recently. **Check:** the archiver (`pg_stat_archiver` failed count), the backup tool logs,
the off-site repository credentials and reachability.

### KoloVibeWalArchiveStaleCritical
WAL archiving stopped or was never reported; the 15-minute RPO is at risk. Until the backup tooling (OPS-08) exists,
this alert fires by design: that is the true state, not a false alarm.

### KoloVibeBackupTooOld
No successful full backup within the threshold, or none reported. **Check:** the backup job and its repository.
Fires by design until OPS-08 is implemented.

### KoloVibePostgresConnectionsHigh
Connections near `max_connections`. **Check:** which databases and roles hold them; a rolling update doubling workers.

### KoloVibeDiskSpaceLow
Free space below the warning ratio. **Check:** `du` on the mount: Docker images, logs, PostgreSQL WAL, broker data.
**Act:** remove unused Docker images (`docker image prune` with no `-a`, after checking the rollback image is kept).
Never delete database or broker files.

### KoloVibeDiskSpaceCritical
Free space below the critical ratio. As above, SEV2; SEV1 if a database or broker volume.

### KoloVibeDiskFillForecast
The mount will fill within the forecast window. Plan capacity in working hours.

### KoloVibeNodeMemoryLow
Available memory below the threshold. **Check:** container memory against limits; the capacity budget.

### KoloVibeContainerOomKilled
A container exceeded its memory limit. **Check:** whether it repeats; the limit against the load-test evidence.

### KoloVibeCertificateExpiringSoon
A TLS certificate expires within the warning window. **Check:** the renewal job or the Cloudflare origin
certificate; renew per the certificate-rotation runbook (OPS-03).

### KoloVibeCertificateExpiryCritical
Expiry within the critical window. Renew now. SEV2.

### KoloVibeSignalJobSilent
A job that emits `KOLOVIBE_SIGNAL` lines stopped. **Check:** the job role's service tasks.

### KoloVibeAuditBacklogOld
Audit evidence waits too long for delivery. Not active until the owner sets the threshold. **Check:** the Audit
service and the delivering service's audit job.

### KoloVibeMediaStalled
Media uploads are stuck in processing. Not active until the owner sets the threshold. **Check:** the media worker,
its queue and R2 egress through the proxy.

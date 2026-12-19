# Production on-call and escalation template (DOC-019, OPS-22)

**Status:** TEMPLATE, 19 December 2026. Every value in angle brackets is an owner decision that DEC-P2-29 leaves
open ("Alert thresholds, escalation policy and the on-call contact remain open"). Nothing here is filled in, and no
real name, e-mail address or telephone number may be committed to this repository. Keep the filled-in copy in the
protected operator note and in Grafana Cloud OnCall; this file records only the structure and the decision state.

Grafana Cloud Free includes on-call for up to three users (DEC-P2-29). Contact points and routing are in
[`infra/observability/grafana/alerting/`](../../infra/observability/grafana/alerting/); severities and the incident
procedure are in the [incident response runbook](Production_Incident_Response_Runbook.md).

## 1. Contacts

| Position | Who | How paged | Backup channel | Hours |
| --- | --- | --- | --- | --- |
| Primary on-call | `<OWNER_VALUE: person>` | Grafana OnCall app or e-mail `<OWNER_VALUE>` | `<OWNER_VALUE>` | `<OWNER_VALUE: e.g. 24x7 or working hours only>` |
| Secondary on-call | `<OWNER_VALUE: person or "none">` | `<OWNER_VALUE>` | `<OWNER_VALUE>` | `<OWNER_VALUE>` |
| Escalation (owner) | `<OWNER_VALUE>` | `<OWNER_VALUE>` | `<OWNER_VALUE>` | Always for SEV1 |
| Privacy reviewer (possible personal-data breach) | `<OWNER_VALUE>` | `<OWNER_VALUE>` | — | As agreed |
| Hosting provider support (OVHcloud) | Account `<OWNER_VALUE>` | Provider ticket | — | Provider hours |
| Cloudflare support | Account `<OWNER_VALUE>` | Dashboard ticket | — | Plan dependent |
| Grafana Cloud support | Stack `<OWNER_VALUE>` | Community / ticket | — | Free tier |

## 2. Response targets

| Severity | Acknowledge within | Update cadence | Target to mitigate |
| --- | --- | --- | --- |
| SEV1 | `<OWNER_VALUE>` | 30 minutes (runbook section 4) | `<OWNER_VALUE>` |
| SEV2 | `<OWNER_VALUE>` | 1 hour | `<OWNER_VALUE>` |
| SEV3 | Next working day | In ticket | `<OWNER_VALUE>` |
| SEV4 | Backlog | — | — |

The RTO of 4 hours and the RPO of 15 minutes (DEC-P2-20) are unproven targets for recovery, not acknowledgement
targets.

## 3. Escalation chain

```
critical alert ──> primary on-call (page)
                     │ not acknowledged within <OWNER_VALUE> minutes
                     ▼
                   secondary on-call (page)          [skip if "none"]
                     │ not acknowledged within <OWNER_VALUE> minutes
                     ▼
                   owner (page and telephone)
warning alert ───> ticket e-mail, next working day
```

Rules that apply whatever the values:

- The owner is told of every SEV1, even if it is already mitigated.
- A suspected personal-data breach goes to the owner and the privacy reviewer at once.
- A suspected credential or key compromise goes to the owner at once; rotation follows the secret runbook.
- A step that needs approval (destructive operation, failover, restore, production deployment) waits for the
  owner, whatever the severity.

## 4. Rota

| Week starting (UTC Monday) | Primary | Secondary |
| --- | --- | --- |
| `<OWNER_VALUE>` | `<OWNER_VALUE>` | `<OWNER_VALUE>` |

Handover at `<OWNER_VALUE: time, UTC>`: open incidents, silenced alerts with their expiry, planned changes.

## 5. Readiness checklist (all NOT DONE)

- [ ] Grafana Cloud account and stack created by the owner; ingestion tokens issued as Swarm secrets.
- [ ] Contacts in section 1 decided and entered in Grafana OnCall (not here).
- [ ] Response targets in section 2 decided.
- [ ] Alert rules loaded from `infra/observability/rules/rendered/kolovibe-rules.yaml`.
- [ ] Synthetic checks created from `infra/observability/synthetic/checks.yaml`.
- [ ] A synthetic page sent, received and acknowledged by each on-call person, with the times recorded as evidence
      (OPS-22). Until then the paging path is unproven.

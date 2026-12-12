# Observability — pending

Reserved for redacted logging, metrics, alerting and tracing configurations. Monitoring platform and retention policies require an approved decision.

## 27 November 2026

Read-only alert signals for audit backlog, stalled media and the media queue now exist in the job roles (`services/staging_runtime/signals.py`). They are not deployed, and they notify no one until the platform and channel are decided (OD-08). See `docs/operations/R1_Audit_Alert_Signals_2026-11-27.md`.

## 12 December 2026 — structured logs and request correlation (#145)

Every staging service now writes one redacted JSON object per line to stdout (`services/staging_runtime/telemetry.py`). Nothing is sent anywhere. Any collector chosen under OD-08 can read container stdout.

- **Fields:** `ts` (UTC), `level`, `service`, `logger`, `request_id`, and either a redacted `message` or the access fields. An exception is recorded by its type only.
- **Redaction:** bearer tokens, credential-looking `key=value` pairs (password, secret, token, API key, authorization, cookie, signature), e-mail addresses and opaque strings of 32 characters or more are replaced. A message is capped at 2,000 characters.
- **Correlation:** `X-Request-ID` is set on every response.
  - The Gateway always mints the id and never trusts one sent from the internet.
  - Internal services keep a well-formed id (16 to 64 letters, digits or hyphens) from their caller, and mint their own otherwise.
  - The Gateway forwards the id on its signed peer calls. The id is a label only, never authority.
- **Access line:** one `kolovibe.access` line per request: `method`, `route` (identifiers replaced by `{id}`), `status`, `duration_ms`. No query string, body, header value or client address is logged.

**Alert signals these lines support.** The platform derives them once chosen:

| Signal | Source |
| --- | --- |
| 5xx rate per service | `kolovibe.access` lines where `status` is 500 or higher |
| Authentication refusals | `kolovibe.access` lines where `status` is 401 or 403, per route |
| Latency | `duration_ms` per route |
| Audit backlog, stalled media, queue depth | `KOLOVIBE_SIGNAL` lines from `signals.py` |

**Still open (OD-08, ADR-017; owner decisions, not invented here):**
- the monitoring platform and its retention;
- the notification channel;
- alert thresholds;
- named on-call responders and escalation (DOC-019);
- an external watchdog for total outage;
- a received and acknowledged synthetic incident.

Staging is unchanged until an approved operations plan deploys the new image.

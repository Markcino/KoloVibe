# Staging and security defect reverification, 2 December 2026

**Authority:** the owner's accelerated development authorization of 2 December 2026, section 6. It allows local fixes and tests. It does not allow staging, secret, AWS, database-privilege or broker-permission changes; section 3 below is the one consolidated request for those.

**Baseline:** `main` at `eea6bde`. Live staging was last read on 30 November 08:38 UTC ([remediation record](R1_Staging_Remediation_2026-11-27.md)). This pass ran in a cloud container with no SSH route to VM1 or VM2, so **no live state was re-read today**. A "live" status below is the 30 November reading and is marked as such.

## 1. Status of each recorded defect

| Defect | Issue | Repository state at `eea6bde` | Live staging (30 Nov reading) | Done in this pass | Classification |
| --- | --- | --- | --- | --- | --- |
| Points audit delivery (D13-001, signing-key mismatch) | #271 | Fresh Points key wired into the rollout table and stack file (PR #333, merged) | Not applied: 11 Points events undelivered on 27 Nov | Nothing new; execution is plan G (section 3) | Blocked by approval |
| Content and Creators audit delivery (D13-002) | #272 | `deliver-audit` roles and stack services exist; keys allowed (#292) | Not deployed: no job, 6 Content events undelivered | Application code is owned by the Phase 3 thread | Blocked by approval (needs release D) |
| Worker CPU and memory capacity (D13-004) | #274 | Budget proposal ready; stack reservations sum to 1.95 CPU | 2000m of 2000m reserved on VM2; 24-hour measurement captured only 1.7 h | Nothing new; measurement needs VM2 | Blocked by approval |
| Nginx rate limiting and trusted client address (D12-001) | #325 | Edge config on `main`; Gateway header `CF-Connecting-IP` set by the cluster rollout table | Edge limits live since 27 Nov 12:45 UTC and verified (76 of 100 burst requests got 429). Gateway does not read the header until release D | Nothing new | Edge: Accepted with evidence. Gateway: Blocked by approval (release D) |
| Missing security headers | #151 | Normal API responses carry HSTS, nosniff, `X-Frame-Options`, `Referrer-Policy` and COOP from Django. **Defect found:** responses refused by the restricted-staging gate (HTTPS required, gated route) are returned before Django's security middleware and carry none of them. No API response has a content security policy | Same code is deployed | **Fixed:** new outermost `ApiSecurityHeadersMiddleware`. Tests in `scripts/test_api_security_headers.py` | Development complete; deploys with release D |
| RabbitMQ retry and dead-letter handling | #311 | **Defect confirmed:** Points retried database errors forever (`max_retries=None`); Identity, Creators, Moderation and Business retried any database error 10 times on Celery's own schedule; Content used a linear 30 to 180 s schedule with 12 retries; Engagement never retried. No dead-letter queue anywhere | No dead-letter policy on the broker (26 Nov) | **Fixed in code:** one shared policy (section 2). Real-broker failure injection passes | Development complete. Broker topology: Blocked by approval |
| Per-service authentication keys | #146 | Per-peer keys and the combined Audit caller map are in the repository; the Points key rotation is prepared | The three broker users are the per-service users (legacy `kolovibe_celery` removed 27 Nov). Points still signs with the R1 key Audit rejects | Nothing new | Partial: completes with plan G |
| Signed-message migration | (DEC-P2-21 item 4) | 21 routes still use the unsigned legacy envelope | Same | Owned by the Phase 3 thread (agreed split) | Missing (Phase 3) |
| Privacy erasure and export completeness | #273, #310, #152 | Erasure roles and dispatchers exist in the repository; lifecycle notice not started | Erasure pipeline not deployed | Owned by the Phase 3 thread | Partial (Phase 3) |
| Restore-safe recovery | #300, #144 | Restore drill on disposable PostgreSQL | No backup or restore has run on staging | Drill re-run locally today: **PASS** (`scripts/test_erasure_restore_drill.py`) | Development complete; staging restore drill Blocked by approval (plan F) |

## 2. What changed in the repository

### RabbitMQ retry and dead letters (#311)

`service/delivery_policy.py`, one identical copy in each consumer service (Points, Engagement, Identity, Creators, Moderation, Business, Content). A drift test keeps the copies equal. It applies the owner's values (DEC-P2-08 as clarified by DEC-P2-21):

- At most **10 deliveries**, and the initial delivery counts.
- Before redelivery n, a wait of uniform(0, min(900, 2 × 2^(n−1))) seconds. The bounds are 2 to 512 s, and the worst case totals 1,022 s.
- Only transient failures are retried: database unavailable, connection or timeout, a lost concurrency race, and service-named outages such as R2. Anything else is dead-lettered at once.
- The redelivery uses Celery's retry, which republishes to the service's own exchange under its existing grant. The attempt count travels in the message headers.
- A **dead-letter record** holds only the record version, service, route, event id, event type, SHA-256 body digest, attempt count, failure class, error type name and time. It never holds the payload, exception text or traceback. Free text in an identifier position is dropped.
- `KOLOVIBE_DEAD_LETTER_MODE=log` is the default. It writes the record to stderr and acknowledges, and needs no broker change. `publish` sends the record with publisher confirms and `mandatory` to `<queue>.deadletter`, which is bound to the service's own exchange. If the record cannot be stored, the delivery is **not** acknowledged: the worker retries for 5 minutes, then requeues it.
- The poison-message guard (D11-001) now also covers tasks with their own base class. The existing real-broker test caught that gap during this work.
- `scripts/ops/render_dead_letter_topology.py` renders the queues and bindings as a definitions fragment. It contains no users or permissions, and the length bound is required (no default).

**Not done:** administrator replay. The catalogue requires administrator, MFA, a single-use step-up, an audited reason and re-publication of the original event id and digest from the owning service's own record. It needs a console screen, a Gateway route and a per-producer re-dispatch, and is the next #311 task. Until then a dead-lettered event is recoverable only by an operator re-dispatching the producer's outbox row.

**Residual risk:** an account that may write to another service's exchange (for example Engagement to `kolovibe.points`) could also route a forged record into that service's dead-letter queue. A record is metadata only, and replay must re-check the event id and digest against the owner's own record, so a forged record cannot cause an effect.

### Security headers

`staging_runtime.middleware.ApiSecurityHeadersMiddleware` is the outermost staging middleware. Every response gets `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, `Cross-Origin-Resource-Policy: same-origin`, a restrictive `Permissions-Policy` and `Cache-Control: no-store`. HSTS is added at the configured age when the request came over TLS. A value set by a view or inner middleware is kept.

The web console already had its own complete set (`web.security.AdminSecurityMiddleware`), so it is unchanged. Responses that Nginx generates itself (429, 403 and 404) still carry only `Cache-Control`. Adding headers there would duplicate Django's headers on proxied responses, so it is left as a low residual.

## 3. Tests run

| Suite | Result |
| --- | --- |
| `scripts/verify_dead_letter_broker.py` (new; real RabbitMQ 3.12.1 over TLS, least-privilege accounts) | **6/6 PASS.** A terminal failure is dead-lettered after 1 delivery with no payload. A transient failure is delivered exactly 10 times, then dead-lettered. A failure that clears is applied with no record. No service account can read a dead-letter queue. A missing binding never loses the delivery. The worker survives |
| `scripts/verify_event_pipeline_broker.py` (existing, real broker and PostgreSQL) | 7/7 PASS. The first run failed test 7 (malformed envelope killed the worker); fixed in `roles.guard_malformed_messages` |
| `scripts/verify_erasure_pipeline_broker.py` | 3/3 PASS |
| `scripts/verify_staging_runtime.py` (eight staging profiles, Gunicorn and TLS) | PASS |
| `scripts/test_erasure_restore_drill.py` | PASS |
| Script unit tests (`unittest discover -s scripts`) | 638 run, 0 failed |
| Service suites: Points, Engagement, Identity, Creators, Moderation, Business, Content, Gateway | All OK |

The broker scripts are not in CI, which has no RabbitMQ, the same as the existing broker scripts. Python here is 3.13; CI uses 3.12.

## 4. Consolidated staging deployment approval request

Nothing below has been done. Each item states the change, how it is checked and how it is rolled back. They are listed in the order they would run.

| # | Change | Why | Check | Rollback |
| --- | --- | --- | --- | --- |
| A | Run the read-only CPU and memory sampler on VM2 for 24 hours, writing a root-only log that is deleted after the summary is recorded | #274 cannot be sized without it; the Mac-based run captured only 1.7 h | Sample count of at least 1,400 | Stop the sampler and delete the log |
| D | Release `main` to staging through the cluster tool: `update-plan`, reviewed migration jobs, rolling API update with automatic rollback | Carries the Gateway trusted client address, the header middleware, the delivery policy (in `log` mode), and Phase 3's audit and erasure code once merged | Release read-back exits 0; anonymous probes; header probe on a gated route; Points queue drains | The cluster tool's recorded restore point and automatic rollback |
| G | Points audit key rotation and combined Audit caller map (already prepared) | #271: 11 undelivered Points audit events | Signed diagnostic POST returns 400, not 403; `points.service_auditdelivery` drains to 0; the 11 events appear in Audit | Return Audit to `kolovibe_audit_callers_auditread_20261122_v1` and Points to the R1 key. No secret is deleted |
| H (new) | Import the dead-letter topology fragment for the three deployed consumer queues (`kolovibe.points`, `kolovibe.engagement`, `kolovibe.content.media`), then set `KOLOVIBE_DEAD_LETTER_MODE=publish` on those consumers | #311 | `list_queues` shows each `.deadletter` queue with its TTL and length bound; `list_permissions` unchanged; one injected terminal event lands as a record | Set the mode back to `log`, then delete the empty `.deadletter` queues |
| I (needs the Phase 3 signing PR first) | Create two secrets per event service (identity, engagement, creators, moderation, content, business, points): `kolovibe_event_signing_key_<svc>`, mounted at `/run/secrets/event_signing_key` with `KOLOVIBE_EVENT_SIGNING_KEY_FILE`, and `kolovibe_event_trust_<svc>`, mounted at `/run/secrets/event_trust` with `KOLOVIBE_EVENT_TRUST_FILE`. Trust maps: Identity trusts Business, Content, Creators, Engagement and Moderation. Engagement trusts Engagement and Identity. Points trusts Engagement and Points. Creators, Moderation, Content and Business trust Identity. Then cut over one route at a time: on the producer, `KOLOVIBE_EVENT_PUBLISH_MODE=signed`, confirm delivery, then remove the type from the consumer's `KOLOVIBE_LEGACY_EVENT_TYPES` | DEC-P2-21 item 4: signed domain-v1 messages for the 21 legacy routes | Per route: signed event applied; an unsigned event of a cut-over type is dead-lettered as terminal | Per route: publish mode back to `legacy` and re-add the type to the consumer's legacy list. Secrets are kept |
| F | Rollback drill on the release from D | Remediation 3.4 and #144 need staging evidence | Drill record | None (the drill is itself a rollback) |

**Owner decisions inside this request:**

1. **Dead-letter queue length bound (H).** This is not set anywhere. I recommend **10,000 messages per queue**. A record is under 1 KB, so that is under 10 MB per queue. At the current staging volume (single-digit events per minute) it is far above 14 days of total failure. `x-overflow=reject-publish` makes an overflow refuse the record and keep the original delivery, rather than silently drop the oldest record.
2. **Order.** I recommend A first, because it is read-only and needs 24 hours. Then D together with G in one maintenance window, then H, then I route by route once its code is merged, then F.

Execution needs the operator at the keyboard for the cluster tool's hidden registry-token prompt, and SSH to VM1 working from the operator's network.

**Approval wording:** "I approve staging plans A, D, G, H, I and F as listed in Staging_Security_Defect_Reverification_2026-12-02.md section 4, with a dead-letter length bound of 10,000."

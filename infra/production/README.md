# KoloVibe production infrastructure (OVHcloud Option B)

**Status: PREPARED, NOT PROVEN.** These files are reviewed, deployable-on-paper code and runbooks. None of them has
been run against any server, provider, tunnel, bucket or database. No server has been ordered. Merging them deploys
nothing and accepts nothing: production stays NO-GO until the gates in the
[deploy and rollback runbook](../../docs/operations/Production_Deploy_and_Rollback_Runbook.md) are met with real evidence.

Target: DEC-P2-20 Option B (three VPS, three schedulable Swarm managers, PostgreSQL primary/standby, three RabbitMQ
quorum members, Cloudflare Tunnel with host Nginx, R2, independent encrypted off-site backups). Observability is
Grafana Cloud Free (DEC-P2-29) and is **not** part of this change (audit OPS-20/21 remain open). Architecture:
[PHASE-02 production OCI/OVH architecture](../../docs/architecture/PHASE-02_Production_OCI_OVH_Architecture_PROPOSED.md)
sections 5 to 10. Gap source: audit `05_infra_data.md`, Critical rows OPS-01, 02, 07, 08 and 09.

## Layout

| Path | What | Audit row |
| --- | --- | --- |
| [`owner-inputs.env.template`](owner-inputs.env.template) | **the one list** of every provider, sizing, network and version value (`<OWNER_VALUE>`) | all |
| [`stack/production.yml`](stack/production.yml) | 12 APIs, 18 reviewed workers/jobs, console, 3 broker members, edge bridge, R2 egress proxy (generated) | OPS-01 |
| [`stack/data-relay.yml`](stack/data-relay.yml) | db-relay alone, deployed as `kolovibe_prod_data` before migrations and the application (generated; D-01) | OPS-01 |
| [`stack/migrations.yml`](stack/migrations.yml) | 12 ordered one-shot migration jobs, the console's `migrate-web` last (generated; run by `scripts/ops/production_migrate.py`) | OPS-14 |
| [`host/`](host/) | cloud-init baseline and idempotent steps 10 to 60 (`--check` default, `--apply` to change) | OPS-02 |
| [`nginx/`](nginx/), [`cloudflared/`](cloudflared/), [`edge/`](edge/) | loopback-only host Nginx, tunnel ingress, socket bridge, db-relay, R2 egress proxy | OPS-03, OPS-18 |
| [`postgres/`](postgres/) | PostgreSQL config, pg_hba, pgBackRest (WAL + PITR), fenced failover, timed restore drill | OPS-07, 08, 09 |
| [`rabbitmq/`](rabbitmq/) | three-member quorum config, password-free definitions template | OPS-15, OPS-16 |
| [`r2/lifecycle-rules.json.template`](r2/lifecycle-rules.json.template) | the one provably safe lifecycle rule (abort incomplete multipart) | OPS-19 |
| [`release/`](release/) | release manifest format (pinned digests, migration heads, file hashes) | OPS-23 |

Tools: `scripts/ops/render_production_stack.py` (renders the stack, `--check`), `render_production_templates.py`
(owner inputs into templates), `production_secrets.py` (Swarm secret bootstrap from operator input),
`production_broker_definitions.py`, `production_migrate.py`, `production_release_manifest.py`, and the validator
`scripts/validate_production_stack.py` with its tests in `scripts/test_validate_production_stack.py` (run in CI by the
existing `unittest discover -s scripts` step).

For console moderation (OI-22), use the approved `PROD_COMMENT_POLICY_VERSION`, `PROD_PHOTO_POLICY_VERSION` and
`PROD_IMAGE_PREVIEW_ORIGIN`. Set an input to an explicit empty value until approved. Empty versions keep the
corresponding decisions unavailable; an empty origin withholds signed previews. Use the exact approved HTTPS origin
without a path. These inputs apply only to the web runtime; privileged access and Gateway capabilities are separately
controlled.

For app sharing (SIM-02), set the approved `PROD_APP_LINK_ORIGIN` to the HTTPS origin of `PROD_API_HOSTNAME`.
The Android and iOS builds must claim that same hostname, and the association inputs must match their signed
identities. Set unapproved inputs explicitly empty; no association means sharing remains unavailable. Store URLs
may be set independently for platform update and fallback links. The API ingress routes only the two association
files and the shared-video fallback in addition to the API and health routes. Separately, Identity uses the approved
`PROD_EXPORT_RETRIEVAL_SECONDS`; leave it empty until approved. This window does not set data retention policy.

## Topology choices made here (technical decisions delegated to this change, reviewable)

1. **PostgreSQL on the host, not in Swarm** (m1 primary, m2 standby). pgBackRest, streaming replication, `pg_rewind`
   and fencing are host operations; Swarm rescheduling must never move a database volume (architecture section 5).
2. **db-relay**: application containers sit on internal overlays only and reach PostgreSQL through one HAProxy TCP
   relay (alias `kolovibe-db`, TLS end to end, one backend = the current primary). Failover is one config change, and
   only db-relay, the R2 proxy and Identity (mail, push) have any route off the overlays.
3. **Edge bridge reused from staging**: host Nginx reaches Gateway and console through Unix sockets, so no Django port
   is published on any host and nothing listens publicly on 80/443.
4. **One broker vhost with per-account patterns** (not per-service vhosts): exchanges are vhost-scoped and the reviewed
   cross-service writes need one vhost; isolation is the reviewed configure/write/read patterns.
5. **Inter-node broker and overlay traffic rely on Swarm encrypted overlays** (IPsec). Erlang distribution TLS and
   client certificates (`fail_if_no_peer_cert = true`) are open items (RMQ-1, RMQ-2 below).
6. **Ubuntu 24.04 LTS** host baseline; nftables in its own table (never flushing Docker's rules); container egress
   narrowed in `DOCKER-USER`; no-new-privileges daemon-wide because stack deploy ignores per-service `security_opt`.
7. **Every service at one replica, `stop-first`**: architecture section 5 adds stateless replicas only after measured
   headroom; a stop-first update means a short per-service interruption, which is accepted until #160/#274 data exist.

## Blockers this change does not remove (each needs work or an owner decision)

* **B-1 Application production profile.** Merged in PR 480 (settings tests only; never run on a host). The stack now
  supplies what that profile reads: the activation switches and per-service capability lists as owner inputs with no
  opening default, the console's hostnames, database name, host and login, a console probe that sends an approved
  Host and `X-Forwarded-Proto: https`, `gateway` among the Gateway's allowed hosts, the profile files the migration
  jobs load, and the SEC-02 step-up key on Identity and trust file on Finance. Runtime acceptance is still unproven.
* **B-2 Private network** between the three VPS must be provider-confirmed (architecture section 6). No public 4789.
* **B-3 Broker processes for Finance, Events, Business and Advertising.** Resolved for erasure only by
  [DEC-P2-33](../../docs/governance/Owner_Decisions_Phase2_2026-11-30.md#dec-p2-33--erasure-only-workers-for-business-finance-events-and-advertising-e-09)
  (local end-to-end test E-09, 21 December 2026). Each service runs `<service>-consumer` and `<service>-dispatch`
  (roles in `staging_runtime/roles.py`, production only), carrying exactly the worker-only `privacy_erasure` capability.
  Outside local development the worker accepts only Identity's privacy erasure and export requests; every other event
  is refused at verification and dead-lettered as terminal. Each account consumes only its own queue and writes only to
  it and Identity's exchange (Finance's payment-fact write to Events is withheld), and each trust file names Identity
  alone. Their APIs carry no broker account. Every feature of these services, and every money, payout, ticket and ad
  path, stays closed. Finance, Events and Advertising need the owner broker timeouts
  `PROD_BROKER_{CONNECT,PUBLISH,CONFIRM}_TIMEOUT_SECONDS`. Prepared, not proven: never run on a host.
  E-09 retest (21 to 25 December 2026): every broker process publishes signed events (Identity accepts only signed
  replies), Points runs its own reply dispatcher `points-dispatch`, and the validator checks the whole erasure and
  export round trip against the event catalogue (DTD-054 to DTD-056).
* **B-4 HMAC caller/peer maps** (`*_callers`, `*_trusted_peers`, `*_outbound`, `*_audit_*`, approvals) are supplied as
  prepared files; a production profile of `scripts/ops/generate_r1_secrets.py` is audit OPS-04 (High).
* **RMQ-1/RMQ-2** client certificates and Erlang distribution TLS; **G-7** the absolute Erlang-cookie secret target and
  the image uids (RabbitMQ `RABBITMQ_IMAGE_UID`, HAProxy 99, Squid 13) must be verified on the exact reviewed digests.
* Observability (OPS-20/21/22), provenance (OPS-26), load tests (OPS-28) and the DR runbook (OPS-10) remain open.

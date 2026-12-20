# Local control test of the production stack, 20 December 2026

**Status:** engineering evidence from one laptop. It is **not** staging, capacity or production acceptance.
AWS and every other cloud account were untouched. No live payment, advertising or payout capability was opened.

| Item | Value |
| --- | --- |
| Commit under test | `ef46769c` (`origin/main` on the day) |
| Machine | Intel i5-8259U, 4 cores / 8 threads, 8 GB RAM, macOS 15.8.2, 8.7 GB free disk at the start |
| Runtime | Docker Desktop 29.10.1, single-node Swarm, 3.8 GiB VM. Multipass was not needed |
| Images | Services and console built locally from `infra/docker`. The media-worker image was **not built** (disk) |
| Database | PostgreSQL 17.12 and pgBackRest 2.60.1 in a container, using the production templates. The architecture's last pipeline baseline is PostgreSQL 16 |
| Broker | Public `rabbitmq:4-alpine` (4.4.2), one member. Not the reviewed DHI image |
| Secrets | 126 throwaway values made by `scripts/ops/production_secrets.py`, kept outside the repository |

## 1. Result

The application code passes its database and broker suites, and the main journeys work end to end. **The production
stack file cannot start as committed** (D-03, D-04, D-05). With local corrections, all 33 processes ran.

| Area | Result |
| --- | --- |
| Offline validator with real local inputs | PASS, but it does not detect D-03 to D-06 or D-11 |
| Ordered migrations (`production_migrate.py`, 11 jobs, 75 s) | PASS once the database relay was started by hand (D-01) |
| Production stack deployed unmodified | **FAIL** (D-03; D-04 and D-05 appear once D-03 is corrected) |
| Production stack with the corrections in section 3 | PASS, 33 of 33 processes running |
| Smoke journeys through TLS edge, Nginx, socket bridge and Gateway | 44 PASS, 1 FAIL (D-08), same result after a full restart |
| Comments, signed in | **FAIL**, 503 (D-07) |
| Console: administrator MFA sign-in, ordinary viewer refused | PASS, after creating the console schema by hand (D-02) |
| PostgreSQL and RabbitMQ verifiers (section 4) | 14 of 14 PASS |
| Encrypted backup, WAL archive check | PASS |
| Point-in-time restore drill, script as committed | **FAIL** (D-09, then D-10) |
| Point-in-time restore drill, copy with D-09 and D-10 fixed | PASS, 17 s, 42.7 MB database |
| Automatic rollback: crashing image, refused configuration | PASS (100 s and 75 s) |
| Manual `docker service rollback` | PASS |
| Recovery after a database outage of about 4 minutes | **FAIL** (D-06) |
| PostgreSQL crash recovery after Docker Desktop stopped | PASS, accounts and ledger rows intact |
| k6 read and write scripts | **FAIL** thresholds; not a capacity result (section 5) |
| iPhone: build, sign, install, open | PASS on an iPhone 11 Pro Max, iOS 26.5 (Flutter 3.50.1; the project pins 3.47.8) |
| iPhone: account, sign-in, Home, follow, like, session restore, sign-out | PASS (section 6) |
| iPhone: comments | **FAIL** (D-07 confirmed on the device) |
| iPhone: Events organizer, Advertising and check-in scanner screens | BLOCKED: the server keeps both areas closed in this profile |
| Upload, transcode, playback | NOT RUN (no R2 bucket, no media-worker image) |
| Three-member broker, R2 proxy, node placement, standby database, encrypted overlays | NOT RUN |
| Push notifications | NOT RUN (D-11) |

## 2. Defects found

"Blocks deploy" means the first production deployment would fail or lose a main function.

| ID | Severity | Defect | Evidence |
| --- | --- | --- | --- |
| D-01 | Blocks deploy | Runbook section 5 runs migrations before the stack, but `kolovibe-db` exists only once the stack's `db-relay` runs | `failed to resolve host 'kolovibe-db'` from `migrate-identity` |
| D-02 | Blocks deploy | The console has no schema creation, migration job or runbook step | No `web` schema after `schema_isolation.sql`; tables appeared only after a manual `manage.py migrate` |
| D-03 | Blocks deploy | `docker stack deploy` ignores the `tmpfs:` key, so `/tmp` is read-only and the APIs, consumers and console exit | `Mounts=null`; `No usable temporary directory found`. A two-service reproduction shows `volumes: [{type: tmpfs, target: /tmp}]` works, but the validator forbids `volumes` |
| D-04 | Blocks deploy | The readiness probe calls the service by its Swarm name, which Swarm publishes only after the task is healthy. The Gateway probes its public hostname | `URLError: [Errno -3] Try again`; tasks never become healthy |
| D-05 | Blocks deploy | Finance never becomes ready: readiness reads `django_migrations`, which `schema_isolation.sql` withholds and `test_finance_postgres.py` asserts is withheld | `has_table_privilege` = false; `/health/ready` 503 |
| D-06 | Critical | An unhealthy task is stopped and exits 0, and `restart_policy: on-failure` does not restart it | After a database outage all 12 APIs stayed at 0/1 with the database and relay back. Seen again on the Gateway and RabbitMQ under load |
| D-07 | High | Comments always fail for signed-in people in the deployed profile: Creators blocks `/internal/creators/onboarding/standing`. Rules marked `privileged` on Creators and Engagement can never open, because only Gateway and Identity may hold that switch | `Rejected gated staging route`; `route_allowed` returns false with every allowed capability. Creator restrictions return 403 to an MFA administrator |
| D-08 | Critical | One follow or comment blocks the whole Engagement outbox. The event must be signed, and no stack supplies `KOLOVIBE_EVENT_SIGNING_KEY_FILE`. Points stop. By the code, erasure confirmations share the same queue and would stop too (not exercised) | `Event signing key is missing or invalid`; setting only the follow events aside let Points through in 5 s |
| D-09 | High | `restore_drill.sh` cannot start the restored copy on a Debian/PGDG host, where configuration is outside the data directory | `could not access the server configuration file` |
| D-10 | High | `restore_drill.sh` then crashes writing evidence: `psql` without `-q` prints `\pset` messages into the results | `KeyError: 'result'` |
| D-11 | High | Notifications cannot be switched on with privileged sessions: the validator asks Identity for `audit, engagement` peers, the runtime accepts neither that nor `audit` alone. Engagement also has no outbound key in the stack | Both files refused by `--check-settings` |
| D-12 | Medium | `edge-bridge` exits while `gateway` or `web` does not resolve yet, and its five restart attempts can run out | `could not resolve address 'gateway'` |
| D-13 | Low | The k6 read script requests comments without signing in, so that check can never pass | 401 on every comments request |
| D-14 | Low | The app shows the server's internal text "Not enabled in restricted staging" to people on closed screens | Events and Advertising on the iPhone |
| D-15 | Low | A wrong password shows "Your connection or sign-in service may have interrupted the request" | Sign-in on the iPhone, HTTP 401 |

The staging stacks also use the `tmpfs:` key. Their live behaviour was not checked here.

Operational gap, not a defect: Audit needs an `AuditReadGrant` per administrator, and no command or runbook step creates
one. This test inserted it with SQL.

## 3. Differences from the production files

Applied to a generated copy outside the repository:

* `tmpfs:` replaced by a tmpfs mount (D-03); each API maps its own name to loopback, and the Gateway lists `gateway` first (D-04).
* `SELECT` on `finance.django_migrations` granted to the Finance runtime role (D-05).
* One broker member instead of three; no R2 proxy or media worker; node placement removed; small memory limits.
* One Gunicorn worker per API instead of two. Gateway, Content, Creators, Engagement and Identity were returned to two for the second load run.
* Mail went to a local capture server over STARTTLS with a private CA. A TLS listener stood in for Cloudflare.
* Finance, Events and Advertising stayed closed. Creator and video rows, roles and grants were seeded by SQL.

## 4. Verifiers

Run in a disposable container as an unprivileged user on PostgreSQL 17.12 and Debian's RabbitMQ.

| Script | Result |
| --- | --- |
| `test_postgres_foundations.py` | PASS |
| `test_business_postgres.py` | PASS (2 tests) |
| `test_erasure_restore_drill.py` | PASS |
| `test_finance_postgres.py` | PASS (21) |
| `test_events_postgres.py` | PASS (12) |
| `verify_r1_db_preflight.py` | PASS (17) |
| `verify_event_pipeline.py` | PASS (8) |
| `verify_local_journeys.py` | PASS (11) |
| `test_r01_remediation` | PASS (1) |
| `verify_staging_runtime` | PASS |
| `verify_dead_letter_broker.py` | PASS (6) |
| `verify_event_pipeline_broker.py` | PASS (7) |
| `verify_erasure_pipeline_broker.py` | PASS (3) |
| `verify_finance_events_broker.py` | PASS (10) |

`verify_postgres_isolation.py` was NOT RUN on its own.

## 5. Load scripts

The laptop was saturated (load average above 80) and Docker Desktop later stopped, with swap filling the disk. These
figures say nothing about production capacity.

| Run | Outcome |
| --- | --- |
| Read, 3/s, one worker per API | The Gateway failed its probe, stopped and did not return (D-06) |
| Read, 1/s, two workers | Feed, trending, video and search 100%; comments 0% (D-13); p95 1.26 s |
| Read, 3/s, two workers | Same checks; p95 0.91 s; 99 iterations dropped |
| Write, 1/s | Like and unlike 100%; comments 0% (D-07); watch 31%, because older seeded videos had no valid media record |

## 6. Physical iPhone

iPhone 11 Pro Max, iOS 26.5, profile build, development signing, driven through iPhone Mirroring. The app came from a
separate copy of `ef46769c` with one extra entry file that trusts the throwaway test CA; certificate and host name were
still verified. Requests were matched against the edge log. Events, Advertising, Comments and Points flags were on.

| Step | Result | Seen |
| --- | --- | --- |
| Open with the server unreachable (phone on mobile data) | PASS | "Service unavailable" with Try again, no crash |
| Reach the local Gateway over Wi-Fi with verified TLS | PASS | compatibility 200 |
| Saved session from an earlier install | PASS | refresh 401, "Session expired" |
| Empty sign-in form | PASS | both fields flagged, no request sent |
| Register, age and terms, marketing box off by default | PASS | 201 |
| Enter the emailed code | PASS | verify 200, email prefilled for sign-in |
| Wrong password | PASS | 401, field cleared; wording is D-15 |
| Sign in, name step, Home | PASS | live feed and creators |
| Follow, like | PASS | 200; like count 0 to 1 |
| Video details | PASS | details and play count; no media to play |
| Comments | **FAIL** | 503, "Creator service unavailable" (D-07) |
| Events, Advertising | PASS (closed) | 403, "Not available"; wording is D-14 |
| Businesses, Active sessions | PASS | empty states and the current session |
| Force close and reopen | PASS | still signed in |
| Sign out | PASS | 204, landing screen |
| Password screen in the app switcher | PASS | card fully blurred |
| Screenshot block on password screens | Not applicable | iOS offers none; the app covers the app switcher instead (Android not tested) |
| Organizer screens, scanner camera permission, video upload and playback, push | NOT RUN | closed or no bucket |

Observed once and not investigated: the keyboard's Return key did not submit the sign-in form.

## 7. Still to do

1. Fix the defects, then repeat this test from the committed files without local corrections.
2. Run the organizer, advertiser and scanner screens against a development profile that opens them.
3. Run upload, transcode and playback with a disposable bucket and the media-worker image.

# Conditional staging remediation, 27 to 30 November 2026

**Authority:** the owner's conditional approval of 27 November 2026, 12:38 UTC. Plans A, B, C, E and G are approved conditionally. D (new release) is not approved, and F (rollback drill) waits for D. Production stays NO-GO.

**Phase 1 gate before the first write:** PASS. The owner approved the five requirement sets at 12:26 UTC (#328, #329), and CI on `main` at `e4f4593` was green. #330 records it.

**Deployed revision throughout:** v0.542.1, source `38d038056cf77df4d4193e0aecef472dc7226aea`. No image, secret, database, volume, audit record or business data was changed.

## Summary

| Plan | Result | Time (UTC) |
| --- | --- | --- |
| Readback classification (part of B) | **DONE** in the repository. `release-readback` now judges running services only: one-shot jobs are listed as `historical-job` and 0-replica services as `scaled-to-zero`. On staging it **exits 0**: 32 checks PASS, 19 running, 9 historical, 1 scaled to zero | 27 Nov 12:41 |
| B. Historical migration jobs | **DONE.** Removed the 3 superseded finished jobs. The newest migration job for each service (6) is kept as the reviewed template for the next release | 27 Nov 12:42:50 |
| C. Legacy broker user | **DONE.** `kolovibe_celery` was removed after the checks below | 27 Nov 12:44:41 |
| E. Nginx edge controls | **DONE, edge part.** Rate limits and the trusted client address are live on all three vhosts and verified. The Gateway's use of the address (`KOLOVIBE_TRUSTED_CLIENT_IP_HEADER`) needs plan D | 27 Nov 12:45:41 |
| G. Audit keys | **PREPARED, NOT EXECUTED.** The repository change is in this PR. Running it needs this PR merged and the operator at the keyboard for the cluster tool's hidden registry-token prompt | — |
| A. CPU reservations | **BLOCKED.** The 24-hour measurement is incomplete (below) | — |
| D, F | Not approved; nothing done | — |

**Blocker since 30 November:** SSH to VM1 now times out on port 22 from the owner's Mac, while the sites still answer normally through the tunnel (health 200, videos 200, console login 200 at 06:55 UTC). The likely cause is the AWS security group allowing SSH only from an address the Mac no longer has. This is not inferred further; the owner needs to check it in the AWS console. Until then, no further staging operation, readback or measurement can run.

**Update, 30 November 08:38 UTC:** SSH works again from the owner's current network (it failed at 06:55 from a different one), which fits a source-address rule on the security group. A fresh read-only check matches the state left on 27 November: `release-readback` exits 0, 19 services at 1/1, 6 finished jobs and 1 service at 0/0, the Nginx file hash is `5e392c23…`, `nginx` and `cloudflared` are active, and the broker users are the three service users.

## B. Historical migration jobs

1. **State checked:** 9 one-shot jobs, each `Complete`, exit code empty, 0 running tasks.
2. **Plan compared with live state:** the six newest jobs are the only reviewed templates for their services' next migrations (the 26 November rollout cloned them). Removing them would remove a recovery dependency, so they stay:
   - `kolovibe-v05421-migrate-identity`
   - `kolovibe-v05421-migrate-content`
   - `kolovibe-v05311-migrate-audit`
   - `kolovibe-v05311-migrate-creators`
   - `kolovibe-v05311-migrate-moderation`
   - `kolovibe-web-migrate-v03061`
   `kolovibe-r1-jobs_media-worker` (0/0) is part of the deployed `kolovibe-r1-jobs` stack and is not a job, so it also stays.
3. **Evidence preserved:** `docker service inspect` and `docker service ps --no-trunc` of each removed job are in `/root/kolovibe-phase2-planB-20261127T124224Z/` on VM1. The folder is mode 700, the files are mode 600, and there is a `SHA256SUMS` file.

The migrations the removed jobs applied, from `django_migrations` (read-only):

| Removed job | Created | Migrations it applied |
| --- | --- | --- |
| `kolovibe-identity-migrate-0011-v03461` | 22 Nov 16:06 | identity `0011_moderator_invitations` (16:06:20) |
| `kolovibe-v05311-migrate-identity` | 26 Nov 15:23 | identity `0012` to `0015` (15:23:26) |
| `kolovibe-v05311-migrate-content` | 26 Nov 15:26 | content `0011`, `0012` (15:26:17) |

4. **Executed:** `docker service rm` of those three, at 12:42:50.
5. **Verified:** every service still 1/1 except `kolovibe-r1-jobs_media-worker` (0/0, as before). `release-readback` exits 0. `/api/v1/videos` answers 200 and `/api/v1/creators/me` answers 401.
6. **Rollback:** re-create a job from its saved spec. It would only re-run migrations that are already applied, which is a no-op.

## C. Legacy broker user `kolovibe_celery`

1. **Checks:**

| Check | Result |
| --- | --- |
| Active connections | 0 |
| Logins since the earliest broker log line (21 November 10:53) | 0. There were about 40,600 logins by the three service users in that time |
| Swarm secret names containing "celery" | 0 |
| Service environment names containing "celery" | 0 |
| Stack files, scripts and runbooks | Not referenced (repository search) |
| Cron and systemd units on both VMs | Not referenced |
| Permissions | `.*` configure, write and read on `/kolovibe`; no topic permissions; no tags |

2. **Rollback artifact:** the user's own definitions (user, password hash, permissions) were exported to `/root/kolovibe-phase2-planC-20261127T124410Z/kolovibe_celery.definitions.json` on VM2. The folder is mode 700, the file is mode 600, and there is a `SHA256SUMS` file. It holds a password hash, so it stays on the VM.
3. **Executed:** `rabbitmqctl delete_user kolovibe_celery`, at 12:44:41.
4. **Verified:**
   - Users are now `kolovibe_content_r1`, `kolovibe_engagement_r1` and `kolovibe_points_r1`.
   - All three queues show 0 messages and 1 consumer.
   - No alarms.
5. **Rollback:** `rabbitmqctl import_definitions` of the saved file.

## E. Nginx edge controls (D12-001, #325, #151)

1. **The live file matched the reviewed capture:** SHA-256 `462f35fc…01e2e3`, the same as the capture the candidate was built from.
2. **The candidate equalled `main`:** `infra/nginx/vm1-kolovibe-staging.conf`, SHA-256 `5e392c23…49b0b8`.
3. **Trusted boundary:**
   - Every vhost listens on 127.0.0.1 only.
   - The only peer is the local `cloudflared`, and `CF-Connecting-IP` is believed from 127.0.0.1 only.
   - Cloudflare itself refuses a client-supplied `CF-Connecting-IP` (HTTP 403, Cloudflare error 1000), so the header cannot be forged through the edge.
   - Nginx clears `X-Forwarded-For`, `X-Real-IP` and `True-Client-IP`.
4. **Backup:** `/etc/nginx/sites-available/kolovibe-staging.conf.before-phase2-planE-20261127T124540Z`, which is byte-identical to the previous file.
5. **Executed:** the file was installed only after both hash checks passed. `nginx -t` passed, then `systemctl reload nginx` at 12:45:41. The script would have restored the backup on any failure.
   - systemd printed a warning that the nginx unit file had changed on disk. That warning was already there before this change, and the unit was not reloaded.
6. **Verified:**

| Probe | Before | After |
| --- | --- | --- |
| Videos, protected route, console login, console admin, `api` root, health, `/internal/` | 200, 401, 200, —, 401, 200, — | 200, 401, 200, 302, 401, 200, 403 |
| 15 parallel requests (a normal app start) | — | 15 × 200 |
| 60 requests from separate processes | 30 × 200 (30 sent) | 59 × 200, 1 client timeout |
| 100 requests multiplexed on one HTTP/2 connection in 2 s | — | 24 × 200, **76 × 429** |
| Next request 5 s later | — | 200 |

   - Nginx's log attributes every limited request to the tester's public address, not to 127.0.0.1, so one client cannot exhaust the limit for everyone.
7. **Rollback:** copy the backup over the live file, run `nginx -t`, then reload. It takes seconds.
8. **Not yet verified:** the Gateway's own per-client limits. The Gateway does not read the header until `KOLOVIBE_TRUSTED_CLIENT_IP_HEADER` is set through the reviewed R1 rollout, which is part of plan D.

## G. Audit signing keys (D13-001 #271, D13-002 #272)

This uses the owner's choice: fresh, unique keys for each caller, and one combined Audit map, `kolovibe_audit_callers_20261127_v1`.

**Repository change (this PR):**
- The cluster tool's R1 rollout table now mounts `kolovibe_points_outbound_key_20261127_v1` as the Points outbound key. The R1 key stays allowed so the change can be rolled back.
- `infra/swarm/staging-aws.yml` mounts the same new key for `points-consumer` and `points-audit`.
- The combined Audit map and the Content and Creators keys were already allowed (#292).
- The stack validator and 295 cluster, stack, generator and edge tests pass.

**Execution order:** the steps of `R1_Points_Audit_Key_Correction_Plan_2026-11-27.md`, with the combined map from `R1_Content_Creators_Audit_Delivery_Plan_2026-11-27.md` step 3:
1. Fingerprint readback before the change, and the undelivered counts (Points 11, Content 6 on 27 November).
2. Create the Points, Content and Creators keys and the combined map. Values are never shown.
3. Roll Audit with `update-plan` and then `update`.
4. Roll the Points API, then `points-consumer` and `points-audit`, one at a time.
5. Verify:
   - The diagnostic signed POST returns 400, not 403.
   - `points.service_auditdelivery` drains to 0 undelivered rows.
   - The 11 events appear in Audit.

The Content and Creators keys take effect only when their delivery jobs are deployed with plan D. Until then, Content's 6 events stay undelivered and are kept.

**Preconditions still missing:**
- This PR merged.
- SSH restored.
- The operator present for the cluster tool's hidden GHCR token prompt and its restore-point reference. Neither can be supplied by Claude.

**Rollback:** in the referenced plans. Audit returns to `kolovibe_audit_callers_auditread_20261122_v1` and Points to `kolovibe_points_outbound_key_r1_v1`, and no secret is deleted.

## A. Capacity (#274)

The 24-hour read-only measurement ran from the owner's Mac. The Mac slept, so it recorded only **101 samples (about 1.7 hours)**: 27 November 11:58 to 12:51 and 15:00 to 16:19 UTC. That is not the approved observation period, so it is **not used to set reservations**.

A repeat measurement needs one of these:
- the Mac kept awake for 24 hours;
- the owner's yes to run the same sampler on VM2 itself, writing a root-only log as the merged budget proposal describes, and removing it afterwards.

VM2 CPU reservations are still 2000m of 2000m.

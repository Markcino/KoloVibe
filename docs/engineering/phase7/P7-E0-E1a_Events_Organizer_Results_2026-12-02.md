# P7-E0 and P7-E1a results: Events service shell, organizers, team and grants

**Status: Development complete for the backend and Gateway of this slice. Not deployed, not accepted.** 2 December 2026, from `main` at `eea6bde`. Authority: the owner's accelerated development authorization of 2 December 2026 (conditional Phase 3 entry and parallel dependency-based development of Phases 3 to 8, recorded as DEC-P2-25 by the Phase 2 thread), within the E02 direction accepted under DEC-P2-24 and the DEC-P2-23 role split. Phase 2 is not declared PASS by this work.

## What was built

| Area | Change |
| --- | --- |
| New service `services/events` | Django service in the Business pattern: fail-closed settings (local or staging only), shared service-identity verifier and signer (unchanged copies), Gateway-only caller policy `/internal/events/`, one dispatcher with envelope validation, per-object authorization before body validation, throttles, idempotent replay, allowlisted responses, transactional audit evidence with a delivery command |
| Data (migration `0001_initial`, `0002_internal_nonce`) | `Organizer`, `OrganizerMembership` (roles `owner`, `manager`, `checkin`), `OrganizerInvitation` (keyed digest of the code only), `EventsGrant` (reviewer scopes and `organizer_registration`), idempotency, throttle, audit event and delivery, signed-request nonce |
| Operations (15) | Organizer register, list mine, get, update, dashboard; member list; invitation create, revoke, redeem; member role change and removal; organizer close; administrator grant list, create, revoke. Each matches a DOC-205 `p2_*` operation, its roles, membership roles, MFA and step-up |
| Gateway | `service/events.py` and `routes/events.py`, behind two new capabilities `event_organizer` and `event_admin`, closed by default (local flag `KOLOVIBE_LOCAL_EVENTS_ENABLED`; no staging capability). The Business forwarder now takes the target service name and accepts `202` |
| Wiring | `check_structure`, `run_local_service` (events policy file, local flag), service-identity drift test, every service's `test_service_identity` list, `staging_runtime` service set and capability table (Events carries none), cluster table, CI service loop |

## Decisions taken in this slice (routine engineering, recorded here)

1. **Policy values fail closed.** DR-EV-10 (open organizers per account) and DR-EV-12 (team size, pending invitations, invitation lifetime) are not decided. They are read only from a reviewed JSON file (`KOLOVIBE_EVENTS_POLICY_FILE`). A missing or out-of-bounds value answers `503 policy_unavailable`, as DOC-205 declares. No value is defaulted in code.
2. **Registration requires an administrator `organizer_registration` grant** (EV-R-001). Grants are created active by an MFA, step-up administrator; `approved_by` is that administrator. No two-person approval is invented.
3. **Step-up is bound to an action digest.** The purpose is the DOC-205 operationId; the attestation must also carry `action_digest` = SHA-256 of canonical JSON `{"operation", "command"}`. Identity does not yet issue Events proofs (coordinated with the Phase 3 thread), so the Gateway attests none and these six operations refuse with `403 step_up_required`: member role change, member removal, organizer close, grant list, grant create, grant revoke. Because grant creation is one of them, **organizer registration cannot be completed end to end until Identity ships Events step-up**. This is the contract's fail-closed behaviour, not a defect.
4. **Separation of duties.** No self-grant (also a database constraint); a reviewer grant is refused for an account that is or was a member of the scoped organizer, or of any organizer when unscoped; only administrators revoke grants, including another administrator's (DEC-P2-24, O-E02-3). Moderators and administrators cannot hold memberships.
5. **Lifecycle guards.** The last owner cannot be demoted or removed. A suspended organizer cannot close itself out of enforcement or invite. Closure revokes pending invitations. Closure must also refuse open sales and refunds once slices E4 and E5 exist.
6. **Invitation secret.** The code is returned once and never stored or replayed; a replay answers `409 invitation_secret_unavailable`, as DOC-205 specifies.

## Held back, with the reason

| Item | Why | Next step |
| --- | --- | --- |
| Register `events` as an Audit producer (Audit migration `0007`, kinds, subject type `organizer`) and mirror it in `catalogue.yaml` | The Phase 2 review packs pin the catalogue hash; PR #349 moves those checks to the review-baseline commit | Follow-up PR after #349 merges. Until then Events evidence is recorded and retained, and the delivery command retries |
| Promote the 15 operations from `planned` to `local` in DOC-205, and probe Events routes in the route-contract and role-matrix tests | Same pinned-hash reason | Same follow-up PR |
| Privacy erasure and export for Events data | Catalogue routes are planned; belongs with the producer change | Later slice |
| Organizer verification, restriction, suspension (E1b); console pages; Flutter screens | Separate slices; Flutter and console are owned by the Phase 8 thread | E1b next |

## Tests run (local, SQLite; CI runs the same suites)

| Suite | Result |
| --- | --- |
| `services/events` (organizers, team, step-up, grants, registry-driven authorization matrix, envelope tampering, audit delivery, migration round trip, service identity, signing keys, health) | 81 run, PASS, 1 skipped (inherited from the shared service-identity tests) |
| `services/gateway` (includes 8 new Events route tests) | 281 run, PASS, 18 skipped (pre-existing) |
| `services/audit`, `business`, `identity`, and `test_service_identity` in creators, content, engagement, points, moderation | PASS |
| `python -m unittest discover -s scripts` | 612 run, PASS, 4 skipped (pre-existing) |
| `makemigrations --check` for Events, Audit, Gateway, Business, Identity | No changes |
| Bandit on the new code | 0 medium or high; 3 low (`assert` in test helpers) |

Not run here: PostgreSQL integration (`test_business_postgres.py`-style script for Events does not exist yet), Flutter, staging. Nothing is deployed.

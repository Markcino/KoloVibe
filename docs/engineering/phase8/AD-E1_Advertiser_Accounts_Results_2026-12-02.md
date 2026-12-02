# AD E1 results: Advertising service shell, advertiser accounts, team and grants

**Status: Development complete for the backend and Gateway of this slice. Not deployed, not accepted.** 2 December 2026. Stacked on PR #351 (Events P7-E0/E1a). Authority: the owner's accelerated development authorization of 2 December 2026 (Phase 7 Advertising, dependency-approved tasks), the DEC-P2-23 role split and DOC-205 1.4.0-review. Live advertising, paid campaigns, purchase channels and billing are **not** part of this slice and stay disabled.

## What was built

| Area | Change |
| --- | --- |
| New service `services/advertising` | Same structure as Events: fail-closed settings, shared service identity, Gateway-only caller policy `/internal/advertising/`, dispatcher with authorization before validation, throttles, idempotent replay, allowlisted responses, transactional audit evidence and delivery command |
| Data (`0001_initial`, `0002_internal_nonce`) | `Advertiser`, `AdvertiserMembership` (roles `owner`, `manager`, `analyst`), `AdvertiserInvitation` (digest only), `AdvertisingGrant` (`advertiser_review`, `ad_review`, `ad_fraud`, `ad_billing`, `advertiser_registration`), idempotency, throttle, audit, nonce |
| Operations (13) | Advertiser register, list mine, get, update; member list; invitation create, revoke, redeem; member role change and removal; advertiser close; administrator grant list and create. Each matches a DOC-205 `p2_*` operation's roles, membership roles, MFA and step-up |
| Gateway | The Events endpoint became one shared `domain_endpoint(service, operations)` factory; `service/advertising.py` and `routes/advertising.py` use it, behind two new capabilities `advertiser_accounts` and `advertising_admin`, closed by default (local flag `KOLOVIBE_LOCAL_ADVERTISING_ENABLED`; no staging capability) |
| DRY guard | `scripts/test_domain_service_drift.py` fails the build if the dispatcher, validation, error, throttle or step-up modules of Events and Advertising drift apart (domain words normalised) |
| Wiring | Structure check, local launcher (policy file, flag), service-identity lists, staging runtime and capability table (Advertising carries none), cluster table, CI loop |

## Decisions taken in this slice

1. **Policy values fail closed** (DR-AD-10 to DR-AD-15): open advertisers per account, team size, pending invitations and invitation lifetime come only from `KOLOVIBE_ADVERTISING_POLICY_FILE`; absent means `503 policy_unavailable`.
2. **Reviewers cannot be members** (AD-R-005): registration and invitation redemption are refused with `409 reviewer_conflict` for an account holding any active reviewer grant. Reviewer grants are refused for current or past members.
3. **Step-up** as in Events: purpose = DOC-205 operationId plus an action digest. Member role change, member removal, advertiser close, grant list and grant create fail closed until Identity issues Advertising proofs. As with Events, advertiser registration cannot be completed end to end until then.
4. **Analysts read, they do not edit.** Get is open to every member role; update, team and closure follow DOC-205.
5. **The view follows `P2AdvertiserView`:** no description is returned (the schema has none), and `business_id` is omitted until the Business link slice (AD-R-004) is built.

## Contract gaps recorded (no invented endpoints)

| Gap | Effect here | Proposed correction |
| --- | --- | --- |
| DOC-205 has no `DELETE /admin/ad-grants/{id}` (Events has its equivalent under DEC-P2-24 O-E02-3) | Advertising grants cannot be revoked; an expired grant is replaced on re-issue | Add an administrator-only revoke with MFA, step-up and audit, mirroring Events |
| No advertiser dashboard operation | Not built | None needed now; results reads belong to the reporting slice |

## Held back

Same as Events, after PR #349: Audit producer registration and catalogue mirror, DOC-205 promotion of these 13 operations from `planned` to `local`, and route-contract and role-matrix probes. Also later slices: verification (cases, claim, decision), suspension and restoration, Business link, campaigns and creatives, test-mode Google Mobile Ads, billing facts to Finance.

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/advertising` | 81 run, PASS, 1 skipped (inherited shared service-identity test) |
| `services/events` | 81 run, PASS, 1 skipped |
| `services/gateway` (includes 8 new Advertising route tests) | 289 run, PASS, 18 skipped (pre-existing) |
| audit 55, business 244, identity 240, creators 119, content 186, engagement 85, points 68, moderation 96 | PASS (pre-existing skips only) |
| `python -m unittest discover -s scripts` | 613 run, PASS, 4 skipped (pre-existing) |
| `makemigrations --check` in all eleven services | No changes |

Not run: PostgreSQL integration for Advertising, staging. Nothing is deployed.

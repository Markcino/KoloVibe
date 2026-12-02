# Events and Advertising contract follow-up: Audit producers, DOC-205 promotion, advertising grant revoke

**Status: Development complete. Not deployed, not accepted.** 2 December 2026. Stacked on PR #353 (AD E1), which is stacked on PR #351 (Events P7-E0/E1a). This closes the items those two slices held back until PR #349 moved the Phase 2 review-pack checks to the review-baseline commit `eea6bde`. The review packs are not edited or re-pinned.

## Decision recorded here

**AD-CD-01: administrator revoke of Advertising grants (contract correction).** DOC-205 had no way to revoke an Advertising grant, while Events has one under DEC-P2-24 (O-E02-3). Section 3 of the owner's accelerated development authorization delegates contract-inconsistency fixes to engineering, and the coordinator directed that the fix mirror the Events pattern. So this PR adds `DELETE /admin/ad-grants/{id}` (`p2_delete_admin_ad_grants_id`):

- Administrator only, with MFA. Moderators and members are refused at the Gateway and again in the service.
- Step-up is bound to the action: the purpose is the operationId, and the action digest is SHA-256 of canonical JSON `{"operation", "command"}`. Until Identity issues Advertising proofs it fails closed with `403 step_up_required`, like every other step-up operation.
- Any administrator may revoke any grant, including another administrator's, as in Events.
- Revocation records `revoked_reason = administrator_revoked` and writes the audit kind `advertising.grant_revoked` in the same transaction.
- A grant that is unknown or already revoked answers 404.

## What changed

| Area | Change |
| --- | --- |
| Audit | `events` and `advertising` registered as producers (kinds, subject types `organizer` and `advertiser`, caller path). The additive migration `0007_domain_producers` only widens the producer check. Migration checks were parametrised and now run upgrade, rollback refusal and lossless rollback for each new producer |
| Contract guards | `test_audit_contract.py` in Events and Advertising: the kinds each service emits must equal Audit's allowlist. `catalogue.yaml` `audit_http.producers` mirrors them, and `test_full_application_contracts` checks that mirror |
| DOC-205 | The revoke operation was added. 29 operations (15 Events, 14 Advertising) moved from `x-implementation: planned` to `local`, and each description now says it is behind a closed flag. Validates with `openapi-spec-validator` |
| Advertising | `grant_revoke` in the service, the Gateway table and the route. Added to the authorization matrix and grant tests |
| Probes | The anonymous and role Gateway probes enable the Events and Advertising local flags. The four admin grant routes are in the role matrix's `ADMIN_ONLY` set (a moderator is refused without forwarding, and an MFA administrator gets through) |

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `python -m unittest discover -s scripts` | 632 run, PASS, 4 skipped (pre-existing) |
| events 82, advertising 82, audit 57, gateway 289 | PASS (1, 1, 1 and 18 pre-existing or inherited skips) |
| business 244, identity 240, creators 119, content 186, engagement 85, points 68, moderation 96 | PASS (pre-existing skips only) |
| `makemigrations --check` in all eleven services | No changes |

Not run: PostgreSQL integration for audit migration 0007 and for the new services, and staging. Nothing is deployed. Deploying migration 0007 needs an approved operations plan.

## Still open

- Identity step-up proofs for the Events and Advertising purposes (Phase 3 thread). Until they ship, organizer and advertiser registration cannot be completed end to end.
- Privacy erasure and export for Events and Advertising data.
- A PostgreSQL integration script for the new services.

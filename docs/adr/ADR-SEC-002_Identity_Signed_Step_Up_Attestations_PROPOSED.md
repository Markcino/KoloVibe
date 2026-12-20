# ADR-SEC-002 — Identity-signed step-up attestations (PROPOSED)

**Status: PROPOSED, not approved.** Raised by the application security review of 19 December 2026 (audit finding
**SEC-02**, Medium design; ASVS 1.4.1 and 4.1.3, API5:2023). The Finance part is implemented behind configuration in
the same pull request (see "What this change implements"). Approval, key provisioning and the rollout need the owner,
the CISO role and the integration/DevSecOps owner, because the Identity, Gateway and Finance internal contracts and the
secret layout are shared surfaces. No independent security assurance has been performed; AI review does not replace it.

## Context

A staff write to Finance (grant change request and decision, period close request and approval) needs a fresh Identity
step-up proof bound to the account, purpose, audience, resource and the exact command's action digest (Decision G).
Today the Gateway consumes the proof at Identity (`/internal/auth/step-up/consume`) and then states the result, and
the session's MFA state, in the HMAC-signed envelope it sends to Finance (`services/gateway/service/finance.py`
`_step_up`, `business._forward`). Finance re-checks the binding against its own command
(`services/finance/service/authority.py` `require_step_up`), but it trusts the Gateway's word that Identity accepted
the proof and that the session passed MFA. Business, Events and Advertising follow the same pattern.

The trust is therefore single-point: anyone holding the Gateway's outbound HMAC key for Finance can forge an
attestation for any administrator and any command, including Finance grants and period close. The per-caller key,
path allow-list and nonce/timestamp window limit the exposure but do not remove it.

## Options considered

1. **Identity-signed attestation, verified by the consuming service with Identity's public key (chosen).** Identity
   signs what it verified when it consumed the proof; the Gateway relays the signature unchanged; the consumer
   verifies it. Reuses the existing step-up proof format and the existing Ed25519 tooling and key-file format of
   event signing (`service/event_signing.py`). No new network path; Identity's private key never leaves Identity.
2. Per-audience HMAC between Identity and each consumer. Symmetric: every consumer could forge attestations for the
   others that share its key, and key distribution grows per pair. Rejected.
3. The consumer consumes the proof at Identity itself. Removes the relay entirely, but adds a Finance-to-Identity call,
   a new caller grant on Identity and the access token in Finance's request path, which Finance must never see.
   Rejected for now; it can be revisited if a consumer needs Identity's live answer.

## Decision (proposed)

1. **Signed claims.** For an attested purpose Identity's consume answer keeps the existing fields
   (`account_id`, `purpose`, `resource_id`, `action_digest`) and adds
   `attestation = {"v": 1, "key_id", "issued_at", "role", "mfa_verified", "signature"}`. The signature is Ed25519
   over the canonical JSON (`event_signing.canonical`) of
   `{"v": 1, "type": "identity.step_up_attestation", "key_id", "issued_at", "account_id", "purpose", "audience",
   "resource_id", "action_digest", "role", "mfa_verified"}`, every value read by Identity from the consumed proof and
   the live session (the account's current role and whether the session passed MFA). The audience is signed, so an
   attestation for one service cannot be presented to another.
2. **Keys.** A dedicated Identity signing key, separate from the event signing key (purpose separation, ADR-SEC-001):
   `KOLOVIBE_STEP_UP_SIGNING_KEY_FILE` = `{"key_id", "private_key"}` (base64 Ed25519 seed). Consumers hold
   `KOLOVIBE_STEP_UP_TRUST_FILE` = `{"identity": {key_id: public_key}}`; two keys may overlap during a rotation.
   Both are deployment secret files, never Git. Identity loads its key before it consumes a proof, so an unusable key
   answers 503 and never burns the proof.
3. **Gateway.** Relays the attestation unchanged inside `step_up`, after a bounded shape check. It cannot create or
   alter one. Its existing checks stay (the proof must belong to the requesting actor, Identity must echo exactly the
   binding asked for).
4. **Consumer verification.** The consumer recomputes the signed bytes from the envelope fields it is about to act on,
   with its own name as audience, and requires: a trusted key id, a valid signature, `issued_at` no older than the
   proof lifetime (300 s) and no more than 60 s ahead (clock-skew allowance, an engineering default), the attested
   role equal to the envelope role, and attested and envelope MFA both true. Any failure is `403 step_up_required`.
5. **Fail closed.** Attestations are required in every deployed profile (staging and production) and wherever a trust
   file is configured. Only local development without a trust file keeps the Gateway-attested behaviour, so existing
   local tests and journeys are unchanged. A present attestation is always verified, never ignored. A write without
   any proof keeps the existing idempotent-retry rule (the stored answer only, never a new effect).

## What this change implements

- Identity: `services/identity/service/step_up_attestation.py`; `step_up.consume` signs the four Finance staff
  purposes (`ATTESTED_PURPOSES` = `FINANCE_STAFF_PURPOSES`) when the signing key is configured.
- Gateway: `services/gateway/service/finance.py` relays `attestation` inside `step_up`.
- Finance: `services/finance/service/step_up_attestation.py`; `staff_api._envelope` verifies it;
  `FINANCE_STEP_UP_ATTESTATION_REQUIRED` in `services/finance/service/settings.py`.
- Tests: `services/identity/tests/test_step_up_attestation.py`, `services/finance/tests/test_step_up_attestation.py`
  (including a shared deterministic Ed25519 vector, so Finance verifies the exact bytes Identity's code signs, and the
  full staff API suite re-run with attestations required), and a relay test in `services/gateway/tests/test_finance.py`.

No existing check is removed or weakened: the Gateway's checks, Finance's envelope validation, step-up binding,
administrator, MFA, grant, two-person and idempotency rules all still run.

## Follow-up (not in this change)

1. **Business, Events, Advertising and the replay purposes.** Add their purposes to `ATTESTED_PURPOSES`, relay the
   attestation in their Gateway modules, and verify it in each consumer (Business `authz`/envelope, Events, Advertising,
   Engagement and Finance event replay). Each needs its own tests and contract update. Business is named in SEC-02.
2. **MFA and role for reads and non-step-up writes.** Reads and writes that need no step-up still rely on the
   Gateway's envelope for `mfa_verified` and role. A signed Identity session context (the same key, a different
   `type`) would close that gap; it needs its own design because there is no single-use proof to bind it to.
3. **Replay of a captured attestation.** The attestation is bound to one exact command and is short-lived, and
   Identity's proof is single-use, but Finance does not yet record attestation ids. A compromised Gateway could replay
   a captured attestation for the identical command within 300 s under a new idempotency key; Finance's state rules
   (pending change, decided change, period state) refuse a second effect for every current operation. A consumed-
   attestation ledger in Finance (a migration, so integration-agent coordination) would make this explicit.
4. **Deployment inputs.** The production stack now mounts `KOLOVIBE_STEP_UP_SIGNING_KEY_FILE` on the Identity API
   process and `KOLOVIBE_STEP_UP_TRUST_FILE` on the Finance API process; `scripts/ops/production_secrets.py` generates
   both as one Ed25519 pair, and the deploy runbook (section 3) describes rotation. Prepared, not deployed: until a
   deploy proves it, Finance in production refuses every attested write (it has no production route today in any case).
5. **Internal contract record.** Record the consume answer's optional `attestation` field in the internal
   Identity contract documentation when the integration owner next reconciles it.

## Consequences

- A Gateway outbound-key compromise alone can no longer authorize a Finance staff write in a deployed profile.
- One new secret on Identity and one trust file per consumer; rotation follows the event-signing overlap pattern.
- Clock skew between Identity and a consumer beyond 60 s, or a delay over 300 s, refuses the write; the person
  obtains a new proof.

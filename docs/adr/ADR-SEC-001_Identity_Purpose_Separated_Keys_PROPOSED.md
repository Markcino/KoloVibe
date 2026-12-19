# ADR-SEC-001 — Purpose-separated keys for Identity (PROPOSED)

**Status: PROPOSED, not approved.** Raised by the application security review of 19 December 2026 (audit finding
**SEC-06**, Low; ASVS 6.4.1 and 6.4.2). This record changes no code, secret, deployment or policy. Approval, the
rotation runbook and the rollout need the owner, the CISO role and the integration/DevSecOps owner, because the
secret layout of every Identity deployment is a shared surface.

## Context

Identity derives every keyed value from one secret, Django's `SECRET_KEY`
(`DJANGO_SECRET_KEY_FILE` in staging):

| Use | Where | How the key is used |
| --- | --- | --- |
| Access tokens | `services/identity/service/accounts.py` `_issue()`, `_session_for_access()` | `django.core.signing` with salt `kolovibe.identity.access.v1` |
| Refresh-token digests, reauthentication and step-up proof digests, MFA challenge digests, throttle keys | `accounts.py` `_digest()` and its callers, `mfa.py` | `HMAC-SHA256(SECRET_KEY, purpose-prefixed text)` |
| Six-digit verification and reset codes | `accounts.py` `_code_digest()` | `HMAC-SHA256(SHA-256("kolovibe.identity.code.v1\0" + SECRET_KEY), ...)` |

The purposes are already separated by message prefixes and salts, so one use cannot be replayed as another. What
is missing is *key* separation:

- Rotating `SECRET_KEY` invalidates every stored digest at once: all sessions, refresh tokens, pending codes,
  challenges and throttle windows. There is no `SECRET_KEY_FALLBACKS`, so a rotation cannot be staged.
- A leak of the one value compromises every purpose together.

## Proposed decision

1. Add one dedicated Identity root secret for application keys (for example `KOLOVIBE_IDENTITY_KEY_FILE`, a Swarm
   secret owned only by Identity). Keep `SECRET_KEY` for Django's own uses.
2. Derive one key per purpose with HKDF-SHA256 (RFC 5869) from that root, with a fixed, versioned `info` label per
   purpose, for example `kolovibe.identity.access.v1`, `.refresh.v1`, `.code.v1`, `.mfa.v1`, `.throttle.v1`.
   The `cryptography` package already provides HKDF; no new dependency is expected (to be confirmed against the lock).
3. Support a list of previous root secrets for verification only (the same pattern as Django's
   `SECRET_KEY_FALLBACKS`). New values are always produced with the current key; lookups of stored digests try the
   current key first, then each fallback.
4. Migrate without a flag day: deploy with the new root and with the current `SECRET_KEY`-based derivation as the
   only fallback, let existing refresh tokens and codes age out (their configured lifetimes), then remove the
   fallback.

## Consequences

- Rotation of one purpose's key, or of the root, no longer forces a global sign-out.
- Digest lookups by equality (refresh tokens, challenges) need one lookup per active key during a rotation window;
  this is bounded by the number of fallbacks (expected one).
- A new secret must be provisioned in every environment before the code that requires it is deployed.

## Not decided here

- Rotation frequency and the length of the fallback window are owner/security policy values and are not invented
  here; they must be recorded as owner decisions.
- Whether other services (Gateway outbound keys, Finance, Business) adopt the same pattern is out of scope; see
  SEC-02 for the separate step-up attestation design question.

## Verification needed before approval

- Unit tests proving each purpose uses a different derived key, that a fallback verifies but never signs, and that
  removing the fallback invalidates only the old values.
- A staging rotation drill with recorded evidence. Until then the status stays PROPOSED and the finding stays open.

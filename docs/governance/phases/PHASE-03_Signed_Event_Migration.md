# Phase 3: signed domain-v1 event messages (DEC-P2-21 item 4)

Status: **Development complete in code. NOT cut over on any environment.** Every producer still publishes the legacy
three-argument form by default, and every consumer still accepts that form for the event types it handled before.
Nothing here changes a queue, binding, broker grant, secret or stack file on staging.

The catalogue entry `transport.legacy_signing_migration` now says "BUILT in code (Phase 3), NOT cut over on any
environment". The Phase 2 owner review packs read the catalogue at their reviewed commit, so the update does not touch
them.

## 1. What was built

| Part | Where |
|---|---|
| Shared signing module, one identical copy per service | `services/{identity,engagement,creators,moderation,content,business,points}/service/event_signing.py` |
| Producers sign each outgoing message for its single audience | each service's `service/events.py`, through `wire_args(...)` |
| Consumers verify before the inbox and the effect | `receive_event(event_id, event_type, payload, signature=None)` in each `celery_app.py`, and in Content's `media_tasks.py` |
| Tests: identical copies, every producer uses `wire_args`, every consumer calls `verify` first, signing behaviour | `scripts/test_event_signing.py` |
| Proposed per-service secrets (not created anywhere) | `PROPOSED_EVENT_SIGNING` and `PROPOSED_EVENT_TRUST` in `scripts/ops/generate_r1_secrets.py` |

## 2. Wire form and acceptance

A signed message keeps the three legacy positional arguments and adds a fourth:
`[event_id, event_type, payload, {"v": 1, "producer", "audience", "key_id", "issued_at", "signature"}]`.
The Ed25519 signature covers the canonical JSON of `{v, id, type, producer, audience, key_id, issued_at, body_digest}`,
where `body_digest` is the SHA-256 of the canonical payload.

A consumer accepts a signed message only when all of these hold:

- the producer is allowed for that event type (the payload's own fields are never trusted for this);
- the audience is the consumer itself;
- the key id is in the consumer's trust file for that producer;
- the signature verifies;
- `issued_at` is no more than 5 minutes in the future.

Any other message raises `UnverifiedEvent`. That exception is terminal under the shared delivery policy, so the message
is dead-lettered and never retried. Replay of the same event id is still stopped by each consumer's inbox.

| Consumer | Allowed producers |
|---|---|
| Creators, Moderation, Content, Business | Identity, for `privacy.erasure_requested` and `privacy.export_requested` |
| Engagement | Identity, for the two privacy requests; Engagement for its own events |
| Points | Engagement, for `dec003.qualified_view`; Points for its own events |
| Identity | The erasure participants, for their replies. A signed reply's `payload.service` must equal the signing producer |

## 3. Cut-over (operations, needs an approved plan)

Cut-over happens one route at a time:

1. Create the signing key for the producer and the trust file for each consumer. These are files supplied by
   deployment, never Git.
2. Set `KOLOVIBE_EVENT_PUBLISH_MODE=signed` on the producer, and confirm delivery.
3. Remove the type from the consumer's `KOLOVIBE_LEGACY_EVENT_TYPES`, or set it to `none`.

Removing the default legacy lists from code is the last step, once every route is cut over. Creating secrets, changing
the stack file and switching modes on staging all belong to the staging thread's operations plan, not to this change.

## 4. Material engineering decisions

| Id | Decision | Reason |
|---|---|---|
| P3-TD-11 | Ed25519 public-key signatures, not a shared HMAC key | One producer fans out to several consumers. With a public key, a consumer can verify a producer's messages but cannot forge them |
| P3-TD-12 | The signature is a fourth positional argument, not a new envelope or queue | Queues, bindings, broker grants and the dead-letter policy stay unchanged, and dual acceptance is bounded per route |
| P3-TD-13 | Inline keys (`KOLOVIBE_EVENT_SIGNING_KEY`, `KOLOVIBE_EVENT_TRUST`) are read only when `KOLOVIBE_ENV=local` | Deployed environments must use secret files |

## 5. Open items

- The inbox records only the event id. Storing the body digest as well, so that a reused id with a different body can be
  refused, needs a new `event_inbox` column and migration in each consumer. It is not built yet.
- Cross-service notification facts use `domain_wire_args` and `verify_domain` in the same module. They are always
  signed and never accept the legacy form (batch 5a, P3-TD-18 in the implementation audit).

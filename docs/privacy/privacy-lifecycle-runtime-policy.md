# Privacy lifecycle runtime policy (implementation boundary)

This document describes the fail-closed runtime-policy parser introduced for
issue #310. It does not approve or activate an erasure schedule, purge,
production deadline, backup expiry, or completion email.

Identity reads a JSON policy from
`KOLOVIBE_PRIVACY_LIFECYCLE_POLICY_FILE`. The file is optional at process
startup; when it is missing, unreadable, incomplete, malformed, or internally
inconsistent, all lifecycle controls are closed. There are no compiled-in
recovery or retention periods.

The policy schema requires:

| Field | Meaning |
| --- | --- |
| `policy_id` | Opaque policy revision identifier used for traceability. |
| `lifecycle_enabled` | Enables only the reversible request/recovery mechanics, and only in local/test environments in this implementation. |
| `recovery_window_days` | Runtime-supplied recovery window; no value is inferred when configuration is absent. |
| `permanent_erasure_enabled` | Must remain `false`; the parser rejects `true` and the operation guard is unconditionally closed. |
| `scheduled_purge_enabled` | Must remain `false`; the parser rejects `true` and the operation guard is unconditionally closed. |
| `backup_expiry_enabled` | Must remain `false`; the parser rejects `true` and the operation guard is unconditionally closed. |
| `production_enforcement` | Must remain `false`; the parser rejects `true`. A lifecycle flag alone is refused outside local/test. |
| `completion_notice_delivery_enabled` | Must remain `false`; the parser rejects `true` and the delivery guard is unconditionally closed. |

No sample values are supplied for legal retention, production timing, or
completion wording. Approval-shaped booleans are not accepted as policy fields:
an arbitrary JSON file cannot grant legal or owner approval. No completion-copy
registry or GD-12 decision is implemented, so a free-form copy identifier is
not accepted and outbound completion delivery is unconditionally refused. The
provisional recovery schedule recorded in DEC-P2-18 is not a legal approval or
authorization to perform irreversible work. This module does not send email or
invoke a provider.

When the lifecycle is enabled, Identity records the policy revision and start
time on a verified deletion request, makes the account inactive, and revokes
all active sessions in the same transaction. The request remains recoverable
while it is `received` or `in_review`, and only before the configured window.

The recovery endpoint authenticates the inactive account with its email and
current password. It verifies the request owner, lifecycle provenance and
policy revision under row locks, then changes the request to
`declined` / `WITHDRAWN`, marks the account active and audits the result.
Old sessions remain revoked; the person must sign in again. Invalid passwords,
wrong requests, replayed recovery, expired windows and inactive or missing
policy are refused and audited.

This implementation makes Identity's account unavailable, but it does not
claim cross-service hiding of creator, content, Business, Event or Advertising
projections. Durable completion notice storage and purge commands are still
not implemented and must call an independently approved guard before any
operation. Do not treat this local/test lifecycle as end-to-end, staging or
production acceptance.

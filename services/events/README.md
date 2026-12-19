# Events service: operator steps

The Events service sells and admits tickets for organizers. Its rules, validation and authorization live in
`service/`, and the Gateway forwards to it (`services/gateway/service/events.py`). The API contract of record is
DOC-205 (`docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml`). This file describes only the steps an operator runs by
hand. Each command prints ids and counts only, never a body, an amount or a person's details.

## One-time step: the first Events grant (audit BE-02)

Administrators create Events grants through the Gateway (`POST /admin/event-grants`). That needs an MFA
administrator session and an Identity step-up proof, and no administrator may grant to themselves. Before any grant
exists, no reviewer holds `refund_review`, `dispute_review`, `fraud_review`, `organizer_review` or `event_review`.
Run the following command once, to create the first reviewer grant for one named administrator:

1. At Identity, confirm that the account is an active administrator with MFA enabled. Events has no account store,
   so it cannot check this itself.
2. Run the command in the Events service environment:

   ```sh
   python manage.py bootstrap_events_grant \
     --account-id <administrator account id> \
     --grant refund_review \
     --reason-code initial_setup \
     --confirm-mfa-administrator
   ```

   `--grant` accepts one of `organizer_review`, `event_review`, `refund_review`, `dispute_review` or
   `fraud_review`. The command never creates the `organizer_registration` entitlement. `--scope-id <organizer id>`
   limits the grant to one organizer; without it, the grant covers every organizer. The command refuses an account
   that is or was a member of an organizer in scope.

The command refuses to run while any active Events grant exists, and it changes nothing when it refuses. After the
first grant, every grant is created and revoked through the Gateway under the usual rules (MFA, step-up and no
self-grants). The command never revokes or replaces a grant. The bootstrap grant records the operator (the nil
account id) as its requester and approver, and Audit records the step as `events.grant_bootstrapped`.

A grant does nothing by itself. Every review operation still requires an MFA moderator or administrator session with
a verified email. The reviewer separation rules still apply: the reviewer is never a current or past member of the
organizer, and never the buyer or the requester. Step-up is still required where DOC-205 requires it.

## Refund delivery to Finance (issue 319, audit BE-06)

`python manage.py deliver_finance_refunds [--limit N]` sends due approved refunds to Finance. Finance is the only
monetary ledger, and Events never sends an amount. Schedule this command; each run handles at most N refunds
(default 50).

- **Transient failures.** These are network or TLS errors, a 5xx answer, a 408, 425 or 429 answer, or a malformed
  answer. Each counts an attempt and the refund is retried after an exponential backoff, for as long as it takes.
- **Permanent refusals.** Any other 4xx answer, such as `409 refund_amount_zero`, is counted as a refusal. At
  `KOLOVIBE_EVENTS_REFUND_DELIVERY_MAX_REFUSALS` refusals (engineering default 3), delivery stops. The refund records
  Finance's refusal code, Audit records `events.refund_delivery_failed`, and an error is logged with the refund id
  and code.
- **Order of delivery.** Refunds never tried come first, then those whose backoff has passed. A stopped delivery is
  never retried on its own, so refused refunds cannot block newer ones.
- **What staff see.** Staff with `refund_review` see the delivery state on the refund case (`delivery_state`:
  `pending`, `retrying` or `delivery_failed`, plus `delivery_failure_code`). `GET /admin/refunds?delivery=failed`
  lists the stopped deliveries.
- **What the buyer sees.** The refund stays `approved` for the buyer. What the buyer is told after delivery stops is
  an owner decision and is not decided here.

After the cause of a stopped delivery is fixed, requeue it. Audit records this as `events.refund_delivery_requeued`.

```sh
python manage.py requeue_refund_delivery <refund id>
```

The backoff is `KOLOVIBE_EVENTS_REFUND_DELIVERY_BACKOFF_SECONDS` (default 60) doubled for each attempt, up to
`KOLOVIBE_EVENTS_REFUND_DELIVERY_BACKOFF_MAX_SECONDS` (default 3600). These retry values are engineering defaults, not
owner policy, and deployment can change them.

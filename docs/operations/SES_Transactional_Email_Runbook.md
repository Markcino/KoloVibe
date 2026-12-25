# Amazon SES transactional email runbook

**Decision:** DEC-P2-27 O10 (transactional email through Amazon SES, no SMS, marketing opt-in only).
**Status:** Code ready behind configuration. Nothing in this runbook has been carried out. Each AWS step is an
operator action that needs the owner's approved operations plan; this document does not authorize it.

## What the code does

Identity sends every transactional email (verification and reset codes, security notices, notification email and
the deletion-completion notice) through Django's mail backend. With `KOLOVIBE_EMAIL_PROVIDER=ses`, the staging
runtime selects `service.mail.SesSMTPBackend`:

- STARTTLS to the regional SES SMTP endpoint, `email-smtp.<region>.amazonaws.com`, on port 587 or 2587 only.
- Public certificate trust only, TLS 1.2 or later. A private CA file (`KOLOVIBE_SMTP_CA_FILE`) is refused.
- When `KOLOVIBE_SES_CONFIGURATION_SET` is set, every message names that configuration set in the
  `X-SES-CONFIGURATION-SET` header, so SES publishes bounce, complaint and delivery events for it. A malformed name
  stops the send rather than sending without it.
- SMTP credentials stay in the existing secret files, `KOLOVIBE_SMTP_USER_FILE` and `KOLOVIBE_SMTP_PASSWORD_FILE`.
- Any other `KOLOVIBE_EMAIL_PROVIDER` value except `smtp` (the default) stops the service at start-up.

Notification email keeps `KOLOVIBE_NOTIFICATION_EMAIL=smtp`; it uses whichever backend the runtime selected.

## Delivery path (E-18, 25 December 2026)

No Identity HTTP request talks to the mail server. Registration, verification resend, password reset, the
existing-address notice and moderator invitations queue their email in `service_outboundemail`
(`services/identity/service/outbound_mail.py`) in the same transaction as the code or invitation row, and answer at
once. Before this, a 5.3-second SMTP exchange outlasted the Gateway's 5-second upstream timeout and the app showed
"Identity unavailable" for an account that had been created.

- **Sender:** the `identity-mail` process (`--role dispatch-mail`, command `dispatch_identity_mail`, every 5 seconds,
  at most 100 emails a batch). It runs whenever accounts are switched on, holds Identity's SMTP secrets and the egress
  network, and no broker account. It is in `infra/swarm/staging-aws.yml` (zero replicas) and the rendered production
  stack; `scripts/validate_production_stack.py` refuses a stack without it or without egress.
- **Retries:** a connection failure, timeout or 4xx reply is retried with the shared bounded backoff
  (`delivery_policy`, at most 10 attempts). A 5xx reply or a refused recipient fails at once. An email whose code has
  expired is never sent, and a newer code withdraws the unsent email of the older one. Delivery is at least once.
- **Privacy:** the body (which can hold a code) is encrypted at rest with a key derived from Identity's Django secret
  key; the address and body are cleared when the row finishes. Logs carry the kind, error class and attempt only.
  Finished rows are purged after 7 days by `purge-security-rows`; erasure deletes an account's rows.
- **Watch:** a growing count of `state='queued'` rows means the sender is down or the mail server refuses it.

## Configuration

| Variable | Value |
| --- | --- |
| `KOLOVIBE_EMAIL_PROVIDER` | `ses` |
| `KOLOVIBE_SMTP_HOST` | `email-smtp.<region>.amazonaws.com` |
| `KOLOVIBE_SMTP_PORT` | `587` |
| `KOLOVIBE_SMTP_USER_FILE`, `KOLOVIBE_SMTP_PASSWORD_FILE` | Swarm secrets holding the SES SMTP credentials |
| `KOLOVIBE_FROM_EMAIL` | An address on the verified sending domain |
| `KOLOVIBE_SES_CONFIGURATION_SET` | The configuration set name (recommended) |

The region, sending domain and from-address are owner values. They are not set here.

## Operator steps (need an approved operations plan)

1. **Verify the sending domain** in the chosen region as an SES domain identity, with Easy DKIM (2048-bit). Publish
   the three DKIM CNAME records.
2. **Custom MAIL FROM domain**: set a subdomain (for example `mail.<domain>`) with its MX and SPF records, so SPF
   aligns with the from-address domain.
3. **DMARC**: publish a DMARC record for the domain, starting at `p=none` with reporting, then tightening once
   reports show only SES and other approved senders.
4. **Production access**: request removal of the SES sandbox for the region, describing transactional use only.
5. **SMTP credentials**: create a dedicated IAM user whose only permission is `ses:SendRawEmail` on the verified
   identity, with a condition limiting `ses:FromAddress` to the approved from-address. Generate SMTP credentials
   from it and store them only as Swarm secrets. Rotate them on the same schedule as other service credentials.
6. **Suppression**: turn on the account-level suppression list for bounces and complaints.
7. **Configuration set**: create one for transactional mail, with bounce, complaint and delivery events published
   to an SNS topic or CloudWatch, and an alarm on bounce rate above 5% and complaint rate above 0.1% (AWS's review
   thresholds are higher, so these alarms give early warning).
8. **Read-back**: from the identity container, send a verification code to an operator mailbox and confirm DKIM,
   SPF and DMARC all pass in the received headers.

## Not covered

- Receiving email and processing bounce events in the application. Suppression is handled by SES itself.
- Marketing email. Marketing stays opt-in and is not sent through this transport without its own decision.

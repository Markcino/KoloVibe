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

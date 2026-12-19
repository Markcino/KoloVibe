# Advertising service

Advertising owns advertisers, memberships, grants, campaigns, creatives, review, sandbox pricing and invalid-traffic
signals. Its only HTTP surface is the signed internal dispatcher (`/internal/advertising/<operation>`). The Gateway
routes it behind the closed `advertiser_accounts`, `advertising_admin` and `ad_delivery` capabilities. Live delivery,
charging and Finance posting are off. Budgets and rates are sandbox values that charge, reserve and publish nothing.

Run the tests from this directory with a local environment and a fresh secret:

```bash
KOLOVIBE_ENV=local DJANGO_SECRET_KEY=... python manage.py test tests
```

## Step-up (Decision G)

Privileged operations need an Identity step-up proof. The purpose is the DOC-205 operationId. The proof is bound to
one resource and to the action digest of the exact command. The Gateway consumes the proof at Identity and attests
it, and this service checks the attestation in `service/step_up.py`. These operations need a proof: member update
and removal, advertiser closure, advertiser and campaign suspension and restoration, a budget raise, the campaign
rate, and grant list, creation and revocation. Without a proof they fail closed with `403 step_up_required`.

## Bootstrapping the first grant (audit BE-02)

An administrator usually creates grants through `POST /api/v1/admin/ad-grants`, using MFA and a step-up proof.
Administrators cannot grant to themselves. Reviewers need an `ad_review`, `ad_fraud`, `advertiser_review` or
`ad_billing` grant. A one-time command issues the first reviewer grant:

```bash
python manage.py bootstrap_advertising_grant \
  --account-id <grantee account uuid> --approved-by <approving administrator uuid> \
  --grant ad_review [--scope-id <advertiser uuid>] --approval-reference <owner approval record>
# review the dry-run output, then repeat with --apply
```

- The command refuses to run if any Advertising grant row exists (active, revoked or expired). After the first
  grant, use the API.
- It issues reviewer kinds only, never the `advertiser_registration` entitlement. The grantee and the approver
  must be different accounts. It refuses an account that is or was a member of an advertiser in scope.
- With `--apply`, it writes the `advertising.grant_created` audit event in the same transaction, with the approver
  as the actor. The reason code is `owner_bootstrap:<approval reference>`.
- Advertising holds no Identity data. Before you run the command, confirm in Identity that the grantee is an active
  moderator or administrator with MFA and a verified email, and that the approver is an MFA administrator. A grant
  alone authorizes nothing. Every operation that uses a grant also needs an MFA staff session with a verified email,
  and the Gateway attests that session from Identity on each request.

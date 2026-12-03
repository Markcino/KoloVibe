# AD E3 results: campaign drafts, creatives and their review

**Status: Development complete for the Advertising service side of this slice. Not routed, not deployed, not accepted.** 3 December 2026, from `main` at `caf2fa0`. Issue #321 (P7-01, FP-AD-02). Authority: DEC-P2-25 (dependency-based development) and Decision I (sandbox development only). DR-AD-20 to DR-AD-27, DR-AD-30 and DR-AD-62 are **not decided**, so every value they govern is read from `KOLOVIBE_ADVERTISING_POLICY_FILE` and fails closed with `503 policy_unavailable`. Live advertising, paid delivery and payment channels stay closed.

## What was built

The Events E2a/E2b design (drafts, revisions, claim-then-decide review), applied to Advertising.

| Area | Change |
| --- | --- |
| Data (`0004_campaigns_creatives`, additive) | `Campaign` (server-only `state` and `review_state`, budget as integer minor units), `CampaignStateEvent` (append-only history), `CampaignReviewDecision` (append-only), `Creative`, `CreativeVersion` (content written once; a change is a new version), `CreativeReviewDecision` (append-only) |
| Team (11 operations) | Campaign list, get, create, update, submit, cancel; creative create, get, version list, version create, version submit. Owner and manager write, analysts read, only an owner cancels. Every write needs a **verified** advertiser in good standing (AD-R-007), locks advertiser then campaign then creative, and needs the current version |
| Staff (8 operations) | Campaign and creative review: queue, case, claim, decide. Moderator or administrator, MFA, verified email and an `ad_review` grant covering the advertiser. Current or past members and the submitter see a 404. A decision needs the reviewer's own claim, the current version, a reason code from the reviewed vocabulary and the current review policy version |
| Lifecycle | Campaign: `draft -> in_review -> approved / rejected`, or back to `draft` with `review_state` `changes_requested`; `draft` or `approved -> cancelled`. Submission needs a creative version submitted or approved; approval needs an approved creative version, a verified advertiser and today's policy (lead time, placement, budget bounds). Creative version: `draft -> submitted -> approved / changes_requested / rejected`; an unsubmitted draft replaced by a newer one, and an approved version replaced by a newly approved one, become `superseded` |
| Closed flags (`flags.py`) | `LIVE_DELIVERY`, `PAID_DELIVERY`, `PAYMENT_CHANNELS`, `EXTERNAL_DESTINATIONS`: reviewed constants, not settings. An approved campaign stays `approved`; nothing schedules, activates, spends or reserves |
| Destinations (`destinations.py`) | `business_listing` and `event` are typed ids. `external_https` is fully validated (https only; no userinfo, port, IP literal, local or private name, punycode, owner-listed shortener or redirector, or an address carried inside the address) but refused with `409 external_destination_disabled` while its flag is closed, at creation and again at submission and approval |
| Disclosure (`disclosure.py`) | The "Sponsored" label and the advertiser's name are server-applied at delivery (A4), never creative fields. Creative text is plain (no markup, including fullwidth forms) and bounded by policy within the DOC-205 maxima. After the independent review (#378): invisible and layout characters (category Cf such as zero-width space, soft hyphen and bidirectional controls; private-use, unassigned, separators, non-ASCII spaces, blank letters) are refused (400); every letter must be in a script the policy accepts and each word in one script, so look-alikes such as Cyrillic DZE in a Latin word are refused (`409 script_not_accepted`); reserved terms match on an NFKC, mark-stripped, case-folded skeleton, across separators, with `_` in a term as a word boundary (`409 reserved_term`). Residual: look-alike digits ("sp0nsored") and whole-word look-alikes in another accepted script are left to the reviewer |
| Images | `asset_id` answers `400 field_not_supported`. Images wait for the Content-owned shared image pipeline (DEC-P2-02, GD-05; purpose `ad_creative` is planned and disabled). Advertising builds no image handling |
| Review of a closed campaign | A creative version cannot be claimed or approved once its campaign is cancelled, rejected, completed or suspended (`409 campaign_closed`); rejecting or asking for changes stays possible |
| Closure | `advertiser_close` now refuses with `409 campaigns_open` while a campaign is in review, approved or beyond |
| Audit | 15 new `advertising.*` kinds (subject `advertiser` or `account`, ids only), mirrored in Audit's producer allowlist and the catalogue `audit_http` list |

## Policy keys (all required, no defaults)

`campaign_currencies` (DR-AD-21: code, exponent, minimum and maximum total budget in minor units), `campaign_max_flight_days` and `campaign_min_start_lead_hours` (DR-AD-23), `approved_placement_ids` (DR-AD-30), `creative_headline_max_length` and `creative_body_max_length` (DR-AD-26, at most 120 and 500), `creative_text_scripts` (DR-AD-26: script names such as `latin`), `creative_reserved_terms` (DR-AD-62), `campaign_review_reason_codes`, `creative_review_reason_codes`, `campaign_review_policy_version`, `creative_review_policy_version` (DR-AD-24, DR-AD-25; the reason codes carry the prohibited categories), `destination_blocked_hosts` (DR-AD-27, read only while the outward flag is open). The test fixture values are labelled as fixtures and are not proposals.

## Contract gaps recorded

| Gap | Effect here | Proposed correction |
| --- | --- | --- |
| AD-G-3: `P2Creative.asset_id` is required, but DR-AD-26 makes the first release text-only and Content's `ad_creative` purpose is disabled | `asset_id` is refused; text-only creatives are accepted without it | Make `asset_id` optional until the image pipeline serves `ad_creative` |
| AD-G-4: `P2CreativeView` has no creative id or version number, while paths name both a creative and a version | Creative-level answers (create, get) carry the creative id as `id`; version-level answers (version list, version create, submit, staff) carry the version id | Add `creative_id` and `number` to `P2CreativeView` |
| AD-G-5: the DOC-205 campaign lifecycle has no `changes_requested` state, which AD-R-011 lists | A request for changes returns the campaign to `draft` with `review_state` `changes_requested` | Add the state, or confirm this mapping |
| AD-G-6: DOC-205 has no explicit disclosure fields on `P2Creative` | Disclosure is server-applied at delivery, and creative text cannot imitate it | Confirm, or add a server-only `label` to the A4 delivery schema |

## Held back (next slices)

- Gateway routes and the DOC-205 move from `planned` to `local` for the 19 operations (integration owner), with the Gateway role-matrix and route-contract probes.
- Budget change (owner, step-up, floor of spent plus reserved), pause and resume, campaign suspension and restoration, creative appeal and suspension, claim expiry: they need step-up, delivery or undecided time limits.
- Business and Events checks that an in-app destination exists and belongs to the advertiser (DR-AD-11; reviewer-checked for now).

## Tests run (local, SQLite)

| Suite | Result |
| --- | --- |
| `services/advertising` (`python manage.py test tests`, as in CI) | 153 run, PASS, 1 skipped (inherited); 54 new |
| `services/audit` | 57 run, PASS, 1 skipped |
| `makemigrations --check --dry-run` for advertising | No changes |
| `python scripts/check_structure.py`, `python scripts/check_mobile_design.py` | Pass |
| `python -m unittest discover -s scripts -p 'test_*.py'` (domain and identity drift, catalogue audit mirror, contract closure) | 675 run, PASS, 3 skipped |
| Bandit on the new modules | No findings |
| `detect-secrets scan --all-files` then `scripts/check_secret_findings.py` | Pass (after the fixture fix in `6f333bf`) |

Not run: PostgreSQL integration, Gateway routing (no routes exist), staging. Nothing is deployed.

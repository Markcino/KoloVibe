# API inventory (generated)

Source: `docs/architecture/DOC-205_OpenAPI_3_1_DRAFT.yaml` (the contract of record; draft status). **516 contract operations**, including planned operations. By `x-implementation` marker: local 385, local-only 3, planned 117, staging-gated 9, unmarked 2.

Markers, owners and capabilities below come from the contract; they are not deployment or acceptance evidence. Authentication uses the operation override or inherited root security. `+` means all schemes are required; `OR` separates alternatives. Planned operations are not counted as built. Gateway parity checks are in `scripts/test_gateway_route_contract.py`; Business reconciliation checks are in `scripts/test_business_contract_reconciliation.py`.

## Authentication requirements

| Requirement | Operations |
| --- | --- |
| anonymous | 30 |
| bearerAuth | 457 |
| internalCaller + internalTimestamp + internalNonce + internalSignature | 4 |
| providerSignature | 2 |
| serviceIdentity | 23 |

## Operations by tag

| Tag | Operations |
| --- | --- |
| Administration | 25 |
| Advertising | 79 |
| Business | 64 |
| Content | 19 |
| Creators | 14 |
| Discovery | 1 |
| Engagement | 34 |
| Events | 92 |
| Finance | 82 |
| Identity | 40 |
| Internal Events | 11 |
| Moderation | 27 |
| Notifications | 15 |
| Operations | 4 |
| Points | 9 |

## Administration

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GET | /moderation/totals | Administration | bearerAuth | moderator, administrator | local | read_scoped_moderation_totals | moderation | moderation |
| GET | /engagement/fraud-holds | Administration | bearerAuth | moderator, administrator | local | read_active_scoped_fraud_holds | engagement | moderation |
| GET | /admin/creators/{creator_id}/restrictions | Administration | bearerAuth | administrator | local | list_admin_creator_restrictions | creators | media |
| POST | /admin/creators/{creator_id}/restrictions | Administration | bearerAuth | administrator | local | post_admin_creator_restriction | creators | media |
| POST | /admin/creator-restrictions/{restriction_id}/lift | Administration | bearerAuth | administrator | local | post_admin_creator_restriction_lift | creators | media |
| GET | /admin/creator-restriction-appeals | Administration | bearerAuth | administrator | local | list_admin_creator_restriction_appeals | creators | media |
| POST | /admin/creator-restriction-appeals/{appeal_id}/decision | Administration | bearerAuth | administrator | local | post_admin_creator_restriction_appeal_decision | creators | media |
| GET | /admin/rights-holders | Administration | bearerAuth | administrator | local | list_admin_rights_holders | moderation | moderation |
| POST | /admin/rights-holders | Administration | bearerAuth | administrator | local | post_admin_rights_holder | moderation | moderation |
| POST | /admin/rights-holders/{account_id}/revoke | Administration | bearerAuth | administrator | local | post_admin_rights_holder_revoke | moderation | moderation |
| GET | /admin/moderation/assignments | Administration | bearerAuth | administrator | local | list_moderator_assignments | moderation | moderation |
| POST | /admin/moderation/assignments | Administration | bearerAuth | administrator | local | set_moderator_assignment | moderation | moderation |
| GET | /admin/moderation/assignments/summary | Administration | bearerAuth | administrator | local | summarize_moderator_assignments | moderation | moderation |
| GET | /admin/privacy-requests | Administration | bearerAuth | administrator | local | list_admin_privacy_requests | identity | account_management |
| POST | /admin/privacy-requests/{request_id}/review | Administration | bearerAuth | administrator | local | post_admin_privacy_request_review | identity | account_management |
| POST | /admin/privacy-requests/{request_id}/decline | Administration | bearerAuth | administrator | local | post_admin_privacy_request_decline | identity | account_management |
| POST | /admin/privacy-requests/{request_id}/approve-deletion | Administration | bearerAuth | administrator | local | post_admin_privacy_request_approve_deletion | identity | account_management |
| POST | /admin/privacy-requests/{request_id}/approve-access | Administration | bearerAuth | administrator | local | post_admin_privacy_request_approve_access | identity | account_management |
| GET | /admin/accounts/{account_id}/holds | Administration | bearerAuth | administrator | local | list_admin_account_holds | identity | account_management |
| POST | /admin/accounts/{account_id}/holds | Administration | bearerAuth | administrator | local | post_admin_account_hold | identity | account_management |
| POST | /admin/account-holds/{hold_id}/release | Administration | bearerAuth | administrator | local | post_admin_account_hold_release | identity | account_management |
| POST | /admin/accounts/lookup | Administration | bearerAuth | administrator | local | lookup_creator_candidate | identity | account_management |
| GET | /admin/audit | Administration | bearerAuth | moderator, administrator | local | get_admin_audit | audit | audit_read |
| GET | /admin/points/balances | Administration | bearerAuth | administrator | local | get_admin_points_balances | points | points |
| GET | /admin/points/accounts/{account_id} | Administration | bearerAuth | administrator | local | get_admin_points_account | points | points |

## Advertising

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| POST | /advertisers | Advertising | bearerAuth |  | local | p2_post_advertisers | advertising | advertising |
| GET | /advertisers/mine | Advertising | bearerAuth |  | local | p2_get_advertisers_mine | advertising | advertising |
| POST | /advertisers/invitations/redeem | Advertising | bearerAuth |  | local | p2_post_advertisers_invitations_redeem | advertising | advertising |
| GET | /advertisers/{id} | Advertising | bearerAuth |  | local | p2_get_advertisers_id | advertising | advertising |
| PATCH | /advertisers/{id} | Advertising | bearerAuth |  | local | p2_patch_advertisers_id | advertising | advertising |
| POST | /advertisers/{id}/business-link | Advertising | bearerAuth |  | planned | p2_post_advertisers_id_business_link | advertising | advertising |
| GET | /advertisers/{id}/verification | Advertising | bearerAuth |  | local | p2_get_advertisers_id_verification | advertising | advertising |
| POST | /advertisers/{id}/verification | Advertising | bearerAuth |  | local | p2_post_advertisers_id_verification | advertising | advertising |
| POST | /advertisers/{id}/verification/respond | Advertising | bearerAuth |  | local | p2_post_advertisers_id_verification_respond | advertising | advertising |
| GET | /advertisers/{id}/members | Advertising | bearerAuth |  | local | p2_get_advertisers_id_members | advertising | advertising |
| POST | /advertisers/{id}/invitations | Advertising | bearerAuth |  | local | p2_post_advertisers_id_invitations | advertising | advertising |
| DELETE | /advertisers/{id}/invitations/{inv} | Advertising | bearerAuth |  | local | p2_delete_advertisers_id_invitations_inv | advertising | advertising |
| PATCH | /advertisers/{id}/members/{member} | Advertising | bearerAuth |  | local | p2_patch_advertisers_id_members_member | advertising | advertising |
| DELETE | /advertisers/{id}/members/{member} | Advertising | bearerAuth |  | local | p2_delete_advertisers_id_members_member | advertising | advertising |
| POST | /advertisers/{id}/close | Advertising | bearerAuth |  | local | p2_post_advertisers_id_close | advertising | advertising |
| GET | /advertisers/{id}/campaigns | Advertising | bearerAuth |  | local | p2_get_advertisers_id_campaigns | advertising | advertising |
| POST | /advertisers/{id}/campaigns | Advertising | bearerAuth |  | local | p2_post_advertisers_id_campaigns | advertising | advertising |
| GET | /advertisers/{id}/results | Advertising | bearerAuth |  | planned | p2_get_advertisers_id_results | advertising | advertising |
| GET | /advertisers/{id}/invoices | Advertising | bearerAuth |  | planned | p2_get_advertisers_id_invoices | advertising | advertising |
| GET | /advertisers/{id}/invoices/{invoice} | Advertising | bearerAuth |  | planned | p2_get_advertisers_id_invoices_invoice | advertising | advertising |
| GET | /ad-placements | Advertising | bearerAuth |  | planned | p2_get_ad_placements | advertising | advertising |
| GET | /advertisers/{id}/campaigns/{campaign} | Advertising | bearerAuth |  | local | p2_get_advertisers_id_campaigns_campaign | advertising | advertising |
| PATCH | /advertisers/{id}/campaigns/{campaign} | Advertising | bearerAuth |  | local | p2_patch_advertisers_id_campaigns_campaign | advertising | advertising |
| POST | /advertisers/{id}/campaigns/{campaign}/budget | Advertising | bearerAuth |  | local | p2_post_advertisers_id_campaigns_campaign_budget | advertising | advertising |
| POST | /advertisers/{id}/campaigns/{campaign}/submit | Advertising | bearerAuth |  | local | p2_post_advertisers_id_campaigns_campaign_submit | advertising | advertising |
| POST | /advertisers/{id}/campaigns/{campaign}/pause | Advertising | bearerAuth |  | planned | p2_post_advertisers_id_campaigns_campaign_pause | advertising | advertising |
| POST | /advertisers/{id}/campaigns/{campaign}/resume | Advertising | bearerAuth |  | planned | p2_post_advertisers_id_campaigns_campaign_resume | advertising | advertising |
| POST | /advertisers/{id}/campaigns/{campaign}/cancel | Advertising | bearerAuth |  | local | p2_post_advertisers_id_campaigns_campaign_cancel | advertising | advertising |
| GET | /advertisers/{id}/campaigns/{campaign}/results | Advertising | bearerAuth |  | planned | p2_get_advertisers_id_campaigns_campaign_results | advertising | advertising |
| POST | /advertisers/{id}/campaigns/{campaign}/creatives | Advertising | bearerAuth |  | local | p2_post_advertisers_id_campaigns_campaign_creatives | advertising | advertising |
| GET | /advertisers/{id}/campaigns/{campaign}/creatives/{creative} | Advertising | bearerAuth |  | local | p2_get_advertisers_id_campaigns_campaign_creatives_creative | advertising | advertising |
| GET | /advertisers/{id}/campaigns/{campaign}/creatives/{creative}/versions | Advertising | bearerAuth |  | local | p2_get_advertisers_id_campaigns_campaign_creatives_creative_versions | advertising | advertising |
| POST | /advertisers/{id}/campaigns/{campaign}/creatives/{creative}/versions | Advertising | bearerAuth |  | local | p2_post_advertisers_id_campaigns_campaign_creatives_creative_versions | advertising | advertising |
| POST | /advertisers/{id}/campaigns/{campaign}/creatives/{creative}/versions/{version}/submit | Advertising | bearerAuth |  | local | p2_post_advertisers_id_campaigns_campaign_creatives_creative_versions_version_submit | advertising | advertising |
| POST | /advertisers/{id}/campaigns/{campaign}/creatives/{creative}/versions/{version}/appeal | Advertising | bearerAuth |  | local | p2_post_advertisers_id_campaigns_campaign_creatives_creative_versions_version_appeal | advertising | advertising |
| POST | /advertisers/{id}/campaigns/{campaign}/creatives/{creative}/versions/{version}/media | Advertising | bearerAuth |  | planned | p2_post_advertisers_id_campaigns_campaign_creatives_creative_versions_version_media | advertising | advertising |
| POST | /ad-placements/{placement}/decision | Advertising | bearerAuth |  | local | p2_post_ad_placements_placement_decision | advertising | advertising |
| POST | /ad-decisions/{id}/impression | Advertising | bearerAuth |  | local | p2_post_ad_decisions_id_impression | advertising | advertising |
| POST | /ad-decisions/{id}/click | Advertising | bearerAuth |  | local | p2_post_ad_decisions_id_click | advertising | advertising |
| POST | /ad-decisions/{id}/report | Advertising | bearerAuth |  | planned | p2_post_ad_decisions_id_report | advertising | advertising |
| GET | /ad-decisions/{id}/why | Advertising | bearerAuth |  | planned | p2_get_ad_decisions_id_why | advertising | advertising |
| GET | /admin/advertisers/verification | Advertising | bearerAuth |  | local | p2_get_admin_advertisers_verification | advertising | advertising |
| GET | /admin/advertisers/verification/{id} | Advertising | bearerAuth |  | local | p2_get_admin_advertisers_verification_id | advertising | advertising |
| POST | /admin/advertisers/verification/{id}/claim | Advertising | bearerAuth |  | local | p2_post_admin_advertisers_verification_id_claim | advertising | advertising |
| POST | /admin/advertisers/verification/{id}/decision | Advertising | bearerAuth |  | local | p2_post_admin_advertisers_verification_id_decision | advertising | advertising |
| GET | /admin/campaigns/review | Advertising | bearerAuth |  | local | p2_get_admin_campaigns_review | advertising | advertising |
| GET | /admin/campaigns/review/{id} | Advertising | bearerAuth |  | local | p2_get_admin_campaigns_review_id | advertising | advertising |
| POST | /admin/campaigns/review/{id}/claim | Advertising | bearerAuth |  | local | p2_post_admin_campaigns_review_id_claim | advertising | advertising |
| POST | /admin/campaigns/review/{id}/decision | Advertising | bearerAuth |  | local | p2_post_admin_campaigns_review_id_decision | advertising | advertising |
| GET | /admin/creatives/review | Advertising | bearerAuth |  | local | p2_get_admin_creatives_review | advertising | advertising |
| GET | /admin/creatives/review/{id} | Advertising | bearerAuth |  | local | p2_get_admin_creatives_review_id | advertising | advertising |
| POST | /admin/creatives/review/{id}/claim | Advertising | bearerAuth |  | local | p2_post_admin_creatives_review_id_claim | advertising | advertising |
| POST | /admin/creatives/review/{id}/decision | Advertising | bearerAuth |  | local | p2_post_admin_creatives_review_id_decision | advertising | advertising |
| POST | /admin/creatives/appeals/{id}/decision | Advertising | bearerAuth |  | local | p2_post_admin_creatives_appeals_id_decision | advertising | advertising |
| GET | /admin/ad-fraud | Advertising | bearerAuth |  | local | p2_get_admin_ad_fraud | advertising | advertising |
| GET | /admin/ad-fraud/{id} | Advertising | bearerAuth |  | local | p2_get_admin_ad_fraud_id | advertising | advertising |
| POST | /admin/ad-fraud/{id}/claim | Advertising | bearerAuth |  | planned | p2_post_admin_ad_fraud_id_claim | advertising | advertising |
| POST | /admin/ad-fraud/{id}/decision | Advertising | bearerAuth |  | planned | p2_post_admin_ad_fraud_id_decision | advertising | advertising |
| GET | /admin/ad-reports | Advertising | bearerAuth |  | planned | p2_get_admin_ad_reports | advertising | advertising |
| GET | /admin/ad-reports/{id} | Advertising | bearerAuth |  | planned | p2_get_admin_ad_reports_id | advertising | advertising |
| POST | /admin/ad-reports/{id}/claim | Advertising | bearerAuth |  | planned | p2_post_admin_ad_reports_id_claim | advertising | advertising |
| POST | /admin/ad-reports/{id}/decision | Advertising | bearerAuth |  | planned | p2_post_admin_ad_reports_id_decision | advertising | advertising |
| GET | /admin/ad-billing/corrections | Advertising | bearerAuth |  | planned | p2_get_admin_ad_billing_corrections | advertising | advertising |
| GET | /admin/ad-billing/corrections/{id} | Advertising | bearerAuth |  | planned | p2_get_admin_ad_billing_corrections_id | advertising | advertising |
| POST | /admin/ad-billing/corrections/{id}/claim | Advertising | bearerAuth |  | planned | p2_post_admin_ad_billing_corrections_id_claim | advertising | advertising |
| POST | /admin/ad-billing/corrections/{id}/decision | Advertising | bearerAuth |  | planned | p2_post_admin_ad_billing_corrections_id_decision | advertising | advertising |
| POST | /admin/advertisers/{id}/suspend | Advertising | bearerAuth |  | local | p2_post_admin_advertisers_id_suspend | advertising | advertising |
| POST | /admin/advertisers/{id}/restore | Advertising | bearerAuth |  | local | p2_post_admin_advertisers_id_restore | advertising | advertising |
| POST | /admin/campaigns/{id}/suspend | Advertising | bearerAuth |  | local | p2_post_admin_campaigns_id_suspend | advertising | advertising |
| POST | /admin/campaigns/{id}/restore | Advertising | bearerAuth |  | local | p2_post_admin_campaigns_id_restore | advertising | advertising |
| POST | /admin/campaigns/{id}/rate | Advertising | bearerAuth |  | local | p2_post_admin_campaigns_id_rate | advertising | advertising |
| GET | /admin/ad-analytics | Advertising | bearerAuth |  | planned | p2_get_admin_ad_analytics | advertising | advertising |
| GET | /admin/ad-billing/reconciliation | Advertising | bearerAuth |  | planned | p2_get_admin_ad_billing_reconciliation | advertising | advertising |
| GET | /admin/ad-placements | Advertising | bearerAuth |  | planned | p2_get_admin_ad_placements | advertising | advertising |
| POST | /admin/ad-placements | Advertising | bearerAuth |  | planned | p2_post_admin_ad_placements | advertising | advertising |
| GET | /admin/ad-grants | Advertising | bearerAuth |  | local | p2_get_admin_ad_grants | advertising | advertising |
| POST | /admin/ad-grants | Advertising | bearerAuth |  | local | p2_post_admin_ad_grants | advertising | advertising |
| DELETE | /admin/ad-grants/{id} | Advertising | bearerAuth |  | local | p2_delete_admin_ad_grants_id | advertising | advertising |
| PUT | /admin/ads/network-config | Advertising | bearerAuth |  | planned | p2_put_admin_ads_network_config | advertising | advertising |

## Business

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GET | /me/businesses | Business | bearerAuth | viewer, creator | local | get_my_businesses | business | business_owner |
| POST | /me/businesses | Business | bearerAuth | viewer, creator | local | post_my_business | business | business_owner |
| GET | /me/businesses/{business_id} | Business | bearerAuth | viewer, creator | local | get_my_business | business | business_owner |
| GET | /me/businesses/{business_id}/members | Business | bearerAuth | viewer, creator | local | get_my_business_members | business | business_owner |
| POST | /me/businesses/{business_id}/members/invitations | Business | bearerAuth | viewer, creator | local | post_my_business_staff_invitation | business | business_owner |
| DELETE | /me/businesses/{business_id}/members/invitations/{invitation_id} | Business | bearerAuth | viewer, creator | local | delete_my_business_staff_invitation | business | business_owner |
| DELETE | /me/businesses/{business_id}/members/{member_id} | Business | bearerAuth | viewer, creator | local | delete_my_business_member | business | business_owner |
| GET | /me/businesses/{business_id}/transfer | Business | bearerAuth | viewer, creator | local | get_my_business_transfer | business | business_owner |
| POST | /me/businesses/{business_id}/transfer | Business | bearerAuth | viewer, creator | local | post_my_business_transfer | business | business_owner |
| POST | /me/businesses/{business_id}/transfer/accept | Business | bearerAuth | viewer, creator | local | post_my_business_transfer_accept | business | business_owner |
| POST | /me/businesses/{business_id}/transfer/cancel | Business | bearerAuth | viewer, creator | local | post_my_business_transfer_cancel | business | business_owner |
| GET | /me/businesses/{business_id}/closure | Business | bearerAuth | viewer, creator | local | get_my_business_closure | business | business_owner |
| POST | /me/businesses/{business_id}/closure | Business | bearerAuth | viewer, creator | local | post_my_business_closure | business | business_owner |
| POST | /me/businesses/{business_id}/closure/reopen | Business | bearerAuth | viewer, creator | local | post_my_business_closure_reopen | business | business_owner |
| POST | /me/businesses/{business_id}/leave | Business | bearerAuth | viewer, creator | local | post_my_business_leave | business | business_owner |
| POST | /me/business-invitations/redeem | Business | bearerAuth | viewer, creator | local | post_business_invitation_redeem | business | business_owner |
| PUT | /admin/business-registration-grants/{account_id} | Business | bearerAuth | administrator | local | put_business_registration_grant | business | business_review_admin |
| GET | /me/businesses/{business_id}/verification | Business | bearerAuth | viewer, creator | local | get_my_business_verification | business | business_owner |
| POST | /me/businesses/{business_id}/verification | Business | bearerAuth | viewer, creator | local | post_my_business_verification | business | business_owner |
| POST | /me/businesses/{business_id}/verification/evidence | Business | bearerAuth | viewer, creator | local | post_my_business_verification_evidence | business | business_owner |
| GET | /moderation/business-verifications | Business | bearerAuth | moderator, administrator | local | get_business_verification_queue | business | business_review_admin |
| GET | /moderation/business-verifications/{case_id} | Business | bearerAuth | moderator, administrator | local | get_business_verification_case | business | business_review_admin |
| POST | /moderation/business-verifications/{case_id}/claim | Business | bearerAuth | moderator, administrator | local | post_business_verification_claim | business | business_review_admin |
| POST | /moderation/business-verifications/{case_id}/decision | Business | bearerAuth | moderator, administrator | local | post_business_verification_decision | business | business_review_admin |
| PUT | /admin/business-reviewer-grants | Business | bearerAuth | administrator | local | put_business_reviewer_grant | business | business_review_admin |
| GET | /me/businesses/{business_id}/profile | Business | bearerAuth | viewer, creator | local | get_my_business_profile | business | business_owner |
| PATCH | /me/businesses/{business_id}/profile | Business | bearerAuth | viewer, creator | local | patch_my_business_profile | business | business_owner |
| POST | /me/businesses/{business_id}/profile/submit | Business | bearerAuth | viewer, creator | local | post_my_business_profile_submit | business | business_owner |
| PUT | /me/businesses/{business_id}/hours | Business | bearerAuth | viewer, creator | local | put_my_business_hours | business | business_owner |
| GET | /business-categories | Business | anonymous | viewer, creator, moderator, administrator | local | get_business_categories | business | business_discovery |
| PUT | /admin/business-categories/{slug} | Business | bearerAuth | administrator | local | put_business_category | business | business_review_admin |
| GET | /moderation/business-profile-revisions | Business | bearerAuth | moderator, administrator | local | get_business_profile_queue | business | business_review_admin |
| GET | /moderation/business-profile-revisions/{revision_id} | Business | bearerAuth | moderator, administrator | local | get_business_profile_revision | business | business_review_admin |
| POST | /moderation/business-profile-revisions/{revision_id}/decision | Business | bearerAuth | moderator, administrator | local | post_business_profile_decision | business | business_review_admin |
| GET | /businesses | Business | anonymous |  | local | get_businesses | business | business_discovery |
| GET | /businesses/{business_id} | Business | anonymous |  | local | get_business | business | business_discovery |
| GET | /me/businesses/{business_id}/listing | Business | bearerAuth | viewer, creator | local | get_my_business_listing | business | business_owner |
| POST | /me/businesses/{business_id}/listing/publish | Business | bearerAuth | viewer, creator | local | post_my_business_listing_publish | business | business_owner |
| POST | /me/businesses/{business_id}/listing/unpublish | Business | bearerAuth | viewer, creator | local | post_my_business_listing_unpublish | business | business_owner |
| POST | /businesses/{business_id}/inquiries | Business | bearerAuth | viewer, creator | local | post_business_inquiry | business | business_inquiries |
| GET | /me/inquiries | Business | bearerAuth | viewer, creator | local | get_my_inquiries | business | business_inquiries |
| GET | /me/inquiries/{thread_id} | Business | bearerAuth | viewer, creator | local | get_my_inquiry | business | business_inquiries |
| POST | /me/inquiries/{thread_id}/messages | Business | bearerAuth | viewer, creator | local | post_my_inquiry_message | business | business_inquiries |
| POST | /me/inquiries/{thread_id}/close | Business | bearerAuth | viewer, creator | local | post_my_inquiry_close | business | business_inquiries |
| POST | /me/inquiries/{thread_id}/confirm | Business | bearerAuth | viewer, creator | local | post_my_inquiry_confirm | business | business_inquiries |
| GET | /me/businesses/{business_id}/inquiries | Business | bearerAuth | viewer, creator | local | get_my_business_inquiries | business | business_inquiries |
| GET | /me/businesses/{business_id}/inquiries/{thread_id} | Business | bearerAuth | viewer, creator | local | get_my_business_inquiry | business | business_inquiries |
| POST | /me/businesses/{business_id}/inquiries/{thread_id}/messages | Business | bearerAuth | viewer, creator | local | post_my_business_inquiry_reply | business | business_inquiries |
| POST | /me/businesses/{business_id}/inquiries/{thread_id}/close | Business | bearerAuth | viewer, creator | local | post_my_business_inquiry_close | business | business_inquiries |
| POST | /me/businesses/{business_id}/inquiries/{thread_id}/confirm | Business | bearerAuth | viewer, creator | local | post_my_business_inquiry_confirm | business | business_inquiries |
| POST | /me/businesses/{business_id}/inquiries/{thread_id}/block | Business | bearerAuth | viewer, creator | local | post_my_business_inquiry_block | business | business_inquiries |
| GET | /businesses/{business_id}/reviews | Business | anonymous |  | local | get_business_reviews | business | business_reviews |
| POST | /businesses/{business_id}/reviews | Business | bearerAuth | viewer, creator | local | post_business_review | business | business_reviews |
| GET | /me/reviews | Business | bearerAuth | viewer, creator | local | get_my_reviews | business | business_reviews |
| PATCH | /me/reviews/{review_id} | Business | bearerAuth | viewer, creator | local | patch_my_review | business | business_reviews |
| DELETE | /me/reviews/{review_id} | Business | bearerAuth | viewer, creator | local | delete_my_review | business | business_reviews |
| PUT | /me/businesses/{business_id}/reviews/{review_id}/response | Business | bearerAuth | viewer, creator | local | put_my_business_review_response | business | business_reviews |
| DELETE | /me/businesses/{business_id}/reviews/{review_id}/response | Business | bearerAuth | viewer, creator | local | delete_my_business_review_response | business | business_reviews |
| POST | /me/businesses/{business_id}/review-invitations | Business | bearerAuth | viewer, creator | local | post_my_business_review_invitation | business | business_reviews |
| DELETE | /me/businesses/{business_id}/review-invitations/{invitation_id} | Business | bearerAuth | viewer, creator | local | delete_my_business_review_invitation | business | business_reviews |
| POST | /business-reports | Business | bearerAuth | viewer, creator | local | post_business_report | business | business_reviews |
| GET | /moderation/business-reports | Business | bearerAuth | moderator, administrator | local | get_business_report_queue | business | business_review_admin |
| GET | /moderation/business-reports/{report_id} | Business | bearerAuth | moderator, administrator | local | get_business_report | business | business_review_admin |
| POST | /moderation/business-reports/{report_id}/decision | Business | bearerAuth | moderator, administrator | local | post_business_report_decision | business | business_review_admin |

## Content

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GET | /creators/me/analytics | Content | bearerAuth | viewer, creator | local | get_own_creator_analytics | content | analytics |
| GET | /creators/me/videos/{video_id}/analytics | Content | bearerAuth | viewer, creator | local | get_own_video_analytics | content | analytics |
| GET | /creators/me/videos | Content | bearerAuth |  | local | get_own_videos | content | media |
| GET | /creators/me/videos/{video_id} | Content | bearerAuth | viewer, creator | local | get_own_video_detail | content | media |
| GET | /videos | Content | anonymous |  | local | get__videos | content |  |
| POST | /videos | Content | bearerAuth | viewer, creator | local | post__videos | content | media |
| GET | /videos/{video_id} | Content | anonymous |  | local | get__videos_video_id | content |  |
| PATCH | /videos/{video_id} | Content | bearerAuth | viewer, creator | local | patch__videos_video_id | content | media |
| DELETE | /videos/{video_id} | Content | bearerAuth | viewer, creator | local | delete_own_video | content | media |
| POST | /videos/{video_id}/upload-intents | Content | bearerAuth | viewer, creator | local | post__videos_video_id_upload-intents | content | media |
| GET | /videos/{video_id}/upload-status | Content | bearerAuth |  | local | get_video_upload_status | content | media |
| POST | /videos/{video_id}/upload-status | Content | bearerAuth |  | local | post_video_upload_complete | content | media |
| POST | /videos/{video_id}/publish | Content | bearerAuth | viewer, creator | local | post__videos_video_id_publish | content | media |
| POST | /videos/{video_id}/unpublish | Content | bearerAuth | viewer, creator | local | post__videos_video_id_unpublish | content | media |
| GET | /videos/{video_id}/playback | Content | bearerAuth |  | local-only | get__videos_video_id_playback | content |  |
| POST | /me/image-assets | Content | bearerAuth |  | local | p2_post_me_image_assets | content | images |
| GET | /me/image-assets/{id} | Content | bearerAuth |  | local | p2_get_me_image_assets_id | content | images |
| DELETE | /me/image-assets/{id} | Content | bearerAuth |  | local | p2_delete_me_image_assets_id | content | images |
| POST | /me/image-assets/{id}/complete | Content | bearerAuth | viewer, creator | local | p2_post_me_image_assets_id_complete | content | images |

## Creators

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GET | /creator-invitations | Creators | bearerAuth | administrator | staging-gated | get_creator_invitations | creators |  |
| POST | /creator-invitations | Creators | bearerAuth | moderator, administrator | staging-gated | post_creator_invitation | creators |  |
| POST | /creator-invitations/{account_id}/revoke | Creators | bearerAuth | administrator | staging-gated | post_creator_invitation_revoke | creators |  |
| GET | /creator-applications | Creators | bearerAuth | moderator, administrator | staging-gated | get_creator_applications | creators |  |
| POST | /creator-applications/{account_id}/decision | Creators | bearerAuth | moderator, administrator | staging-gated | post_creator_application_decision | creators |  |
| GET | /creators/me/application | Creators | bearerAuth | viewer, creator | staging-gated | get_own_creator_application | creators |  |
| POST | /creators/me/application | Creators | bearerAuth | viewer, creator | staging-gated | post_own_creator_application | creators |  |
| GET | /creators/me/upload-eligibility | Creators | bearerAuth | viewer, creator | staging-gated | get_own_creator_upload_eligibility | creators |  |
| GET | /creators/search | Creators | anonymous |  | local | searchCreators | creators |  |
| GET | /creators/{creator_id} | Creators | anonymous |  | local | get__creators_creator_id | creators |  |
| GET | /creators/me | Creators | bearerAuth | creator | local | getMyCreatorProfile | creators | media |
| PATCH | /creators/me | Creators | bearerAuth | creator | local | patch__creators_me | creators | media |
| GET | /creators/me/restrictions | Creators | bearerAuth | viewer, creator | local | get_own_creator_restrictions | creators | media |
| POST | /creators/me/restrictions/{restriction_id}/appeals | Creators | bearerAuth | viewer, creator | local | post_own_creator_restriction_appeal | creators | media |

## Discovery

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GET | /videos/following | Discovery | bearerAuth |  | local | get_following_videos | engagement | engagement |

## Engagement

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GET | /creators/{creator_id}/follow | Engagement | bearerAuth |  | local | get_creator_follow_status | engagement | engagement |
| PUT | /creators/{creator_id}/follow | Engagement | bearerAuth |  | local | follow_creator | engagement | engagement |
| DELETE | /creators/{creator_id}/follow | Engagement | bearerAuth |  | local | unfollow_creator | engagement | engagement |
| POST | /videos/{video_id}/watch-sessions | Engagement | bearerAuth |  | local-only | startPilotWatchSession | engagement |  |
| POST | /engagement/watch-events | Engagement | bearerAuth |  | local-only | post__engagement_watch-events | engagement |  |
| GET | /videos/{video_id}/like | Engagement | bearerAuth |  | local | get__videos_video_id_like | engagement | engagement |
| PUT | /videos/{video_id}/like | Engagement | bearerAuth |  | local | put__videos_video_id_like | engagement | engagement |
| DELETE | /videos/{video_id}/like | Engagement | bearerAuth |  | local | delete__videos_video_id_like | engagement | engagement |
| POST | /videos/{video_id}/shares | Engagement | bearerAuth | viewer, creator | local | recordVideoShare | engagement | engagement |
| GET | /videos/{video_id}/comments | Engagement | bearerAuth |  | local | p2_get_videos_video_id_comments | engagement | comments |
| POST | /videos/{video_id}/comments | Engagement | bearerAuth |  | local | p2_post_videos_video_id_comments | engagement | comments |
| GET | /comments/{comment_id}/replies | Engagement | bearerAuth |  | local | p2_get_comments_comment_id_replies | engagement | comments |
| POST | /comments/{comment_id}/replies | Engagement | bearerAuth |  | local | p2_post_comments_comment_id_replies | engagement | comments |
| PATCH | /comments/{comment_id} | Engagement | bearerAuth |  | local | p2_patch_comments_comment_id | engagement | comments |
| DELETE | /comments/{comment_id} | Engagement | bearerAuth |  | local | p2_delete_comments_comment_id | engagement | comments |
| POST | /comments/{comment_id}/reports | Engagement | bearerAuth |  | local | p2_post_comments_comment_id_reports | moderation | comments |
| POST | /comments/{comment_id}/appeals | Engagement | bearerAuth |  | local | p2_post_comments_comment_id_appeals | moderation | comments |
| GET | /creators/me/videos/{video_id}/comment-settings | Engagement | bearerAuth |  | local | p2_get_creators_me_videos_video_id_comment_settings | engagement | comments |
| PUT | /creators/me/videos/{video_id}/comment-settings | Engagement | bearerAuth |  | local | p2_put_creators_me_videos_video_id_comment_settings | engagement | comments |
| GET | /me/blocks | Engagement | bearerAuth |  | local | p2_get_me_blocks | engagement | comments |
| POST | /me/blocks | Engagement | bearerAuth |  | local | p2_post_me_blocks | engagement | comments |
| DELETE | /me/blocks/{account_id} | Engagement | bearerAuth |  | local | p2_delete_me_blocks_account_id | engagement | comments |
| GET | /creators/me/videos/{video_id}/held-comments | Engagement | bearerAuth |  | local | p2_get_creators_me_videos_video_id_held_comments | engagement | comments |
| GET | /internal/moderation/comments/{id} | Engagement | serviceIdentity |  | planned | p2_get_internal_moderation_comments_id | engagement | comments |
| POST | /internal/moderation/comments/{id} | Engagement | serviceIdentity |  | local | p2_post_internal_moderation_comments_id | engagement | comments |
| GET | /creators/me/comment-settings | Engagement | bearerAuth |  | local | p2_get_creators_me_comment_settings | engagement | comments |
| PUT | /creators/me/comment-settings | Engagement | bearerAuth |  | local | p2_put_creators_me_comment_settings | engagement | comments |
| DELETE | /creators/me/videos/{video_id}/comments/{comment_id} | Engagement | bearerAuth |  | local | p2_delete_creators_me_videos_video_id_comments_comment_id | engagement | comments |
| PUT | /creators/me/videos/{video_id}/pinned-comment | Engagement | bearerAuth |  | local | p2_put_creators_me_videos_video_id_pinned_comment | engagement | comments |
| POST | /creators/me/videos/{video_id}/held-comments/{comment_id}/release | Engagement | bearerAuth |  | local | p2_post_creators_me_videos_video_id_held_comments_comment_id_release | engagement | comments |
| GET | /admin/comments/configuration | Engagement | bearerAuth |  | local | p2_get_admin_comments_configuration | engagement | comments |
| PUT | /admin/comments/configuration | Engagement | bearerAuth |  | local | p2_put_admin_comments_configuration | engagement | comments |
| GET | /moderation/reports/{report_id}/comment-context | Engagement | bearerAuth |  | local | p2_get_moderation_report_comment_context | moderation | comments |
| GET | /internal/moderation/comment-report-counts/{id} | Engagement | serviceIdentity |  | planned | p2_get_internal_moderation_comment_report_count | moderation | comments |

## Events

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| POST | /organizers | Events | bearerAuth |  | local | p2_post_organizers | events | events |
| GET | /organizers/mine | Events | bearerAuth |  | local | p2_get_organizers_mine | events | events |
| GET | /checkin/assignments | Events | bearerAuth |  | local | p2_get_checkin_assignments | events | events |
| POST | /organizers/invitations/redeem | Events | bearerAuth |  | local | p2_post_organizers_invitations_redeem | events | events |
| GET | /organizers/{id} | Events | bearerAuth |  | local | p2_get_organizers_id | events | events |
| PATCH | /organizers/{id} | Events | bearerAuth |  | local | p2_patch_organizers_id | events | events |
| GET | /organizers/{id}/dashboard | Events | bearerAuth |  | local | p2_get_organizers_id_dashboard | events | events |
| GET | /organizers/{id}/verification | Events | bearerAuth |  | local | p2_get_organizers_id_verification | events | events |
| POST | /organizers/{id}/verification | Events | bearerAuth |  | local | p2_post_organizers_id_verification | events | events |
| POST | /organizers/{id}/verification/respond | Events | bearerAuth |  | local | p2_post_organizers_id_verification_respond | events | events |
| GET | /organizers/{id}/members | Events | bearerAuth |  | local | p2_get_organizers_id_members | events | events |
| POST | /organizers/{id}/invitations | Events | bearerAuth |  | local | p2_post_organizers_id_invitations | events | events |
| DELETE | /organizers/{id}/invitations/{inv} | Events | bearerAuth |  | local | p2_delete_organizers_id_invitations_inv | events | events |
| PATCH | /organizers/{id}/members/{member} | Events | bearerAuth |  | local | p2_patch_organizers_id_members_member | events | events |
| DELETE | /organizers/{id}/members/{member} | Events | bearerAuth |  | local | p2_delete_organizers_id_members_member | events | events |
| POST | /organizers/{id}/close | Events | bearerAuth |  | local | p2_post_organizers_id_close | events | events |
| GET | /organizers/{id}/venues | Events | bearerAuth |  | local | p2_get_organizers_id_venues | events | events |
| POST | /organizers/{id}/venues | Events | bearerAuth |  | local | p2_post_organizers_id_venues | events | events |
| PATCH | /organizers/{id}/venues/{venue} | Events | bearerAuth |  | local | p2_patch_organizers_id_venues_venue | events | events |
| GET | /organizers/{id}/events | Events | bearerAuth |  | local | p2_get_organizers_id_events | events | events |
| POST | /organizers/{id}/events | Events | bearerAuth |  | local | p2_post_organizers_id_events | events | events |
| GET | /organizers/{id}/events/{event} | Events | bearerAuth |  | local | p2_get_organizers_id_events_event | events | events |
| PATCH | /organizers/{id}/events/{event} | Events | bearerAuth |  | local | p2_patch_organizers_id_events_event | events | events |
| POST | /organizers/{id}/events/{event}/submit | Events | bearerAuth |  | local | p2_post_organizers_id_events_event_submit | events | events |
| POST | /organizers/{id}/events/{event}/withdraw | Events | bearerAuth |  | local | p2_post_organizers_id_events_event_withdraw | events | events |
| POST | /organizers/{id}/events/{event}/publish | Events | bearerAuth |  | local | p2_post_organizers_id_events_event_publish | events | events |
| POST | /organizers/{id}/events/{event}/unpublish | Events | bearerAuth |  | local | p2_post_organizers_id_events_event_unpublish | events | events |
| POST | /organizers/{id}/events/{event}/cancel | Events | bearerAuth |  | local | p2_post_organizers_id_events_event_cancel | events | events |
| GET | /event-categories | Events | anonymous |  | local | p2_get_event_categories | events | events |
| GET | /events | Events | anonymous |  | local | p2_get_events | events | events |
| GET | /events/{event} | Events | anonymous |  | local | p2_get_events_event | events | events |
| GET | /events/{event}/ticket-types | Events | anonymous |  | local | p2_get_events_event_ticket_types | events | events |
| PUT | /organizers/{id}/events/{event}/refund-terms | Events | bearerAuth |  | local | p2_put_organizers_id_events_event_refund_terms | events | events |
| GET | /organizers/{id}/events/{event}/ticket-types | Events | bearerAuth |  | local | p2_get_organizers_id_events_event_ticket_types | events | events |
| POST | /organizers/{id}/events/{event}/ticket-types | Events | bearerAuth |  | local | p2_post_organizers_id_events_event_ticket_types | events | events |
| PATCH | /organizers/{id}/events/{event}/ticket-types/{ticket_type} | Events | bearerAuth |  | local | p2_patch_organizers_id_events_event_ticket_types_ticket_type | events | events |
| POST | /organizers/{id}/events/{event}/ticket-types/{ticket_type}/pause | Events | bearerAuth |  | local | p2_post_organizers_id_events_event_ticket_types_ticket_type_pause | events | events |
| GET | /events/{event}/refund-terms | Events | bearerAuth |  | local | p2_get_events_event_refund_terms | events | events |
| POST | /events/{event}/reservations | Events | bearerAuth |  | local | p2_post_events_event_reservations | events | events |
| GET | /reservations/{id} | Events | bearerAuth |  | local | p2_get_reservations_id | events | events |
| DELETE | /reservations/{id} | Events | bearerAuth |  | local | p2_delete_reservations_id | events | events |
| POST | /events/{event}/orders | Events | bearerAuth |  | local | p2_post_events_event_orders | events | events |
| GET | /orders | Events | bearerAuth |  | local | p2_get_orders | events | events |
| GET | /orders/{id} | Events | bearerAuth |  | local | p2_get_orders_id | events | events |
| POST | /orders/{id}/cancel | Events | bearerAuth |  | local | p2_post_orders_id_cancel | events | events |
| POST | /orders/{id}/refund-request | Events | bearerAuth |  | local | p2_post_orders_id_refund_request | events | events |
| GET | /refunds/{id} | Events | bearerAuth |  | local | p2_get_refunds_id | events | events |
| GET | /organizers/{id}/events/{event}/orders | Events | bearerAuth |  | local | p2_get_organizers_id_events_event_orders | events | events |
| GET | /tickets | Events | bearerAuth |  | local | p2_get_tickets | events | events |
| GET | /tickets/{id} | Events | bearerAuth |  | local | p2_get_tickets_id | events | events |
| GET | /tickets/{id}/credential | Events | bearerAuth |  | local | p2_get_tickets_id_credential | events | events |
| POST | /tickets/{id}/credential/reissue | Events | bearerAuth |  | local | p2_post_tickets_id_credential_reissue | events | events |
| POST | /tickets/{id}/disputes | Events | bearerAuth |  | local | p2_post_tickets_id_disputes | events | events |
| POST | /organizers/{id}/events/{event}/checkin-staff | Events | bearerAuth |  | local | p2_post_organizers_id_events_event_checkin_staff | events | events |
| DELETE | /organizers/{id}/events/{event}/checkin-staff | Events | bearerAuth |  | local | p2_delete_organizers_id_events_event_checkin_staff | events | events |
| GET | /ticket-disputes | Events | bearerAuth |  | local | p2_get_ticket_disputes | events | events |
| POST | /events/{event}/checkin | Events | bearerAuth |  | local | p2_post_events_event_checkin | events | events |
| GET | /events/{event}/checkin/summary | Events | bearerAuth |  | local | p2_get_events_event_checkin_summary | events | events |
| GET | /admin/organizers/verification | Events | bearerAuth |  | local | p2_get_admin_organizers_verification | events | events |
| GET | /admin/organizers/verification/{id} | Events | bearerAuth |  | local | p2_get_admin_organizers_verification_id | events | events |
| POST | /admin/organizers/verification/{id}/claim | Events | bearerAuth |  | local | p2_post_admin_organizers_verification_id_claim | events | events |
| POST | /admin/organizers/verification/{id}/decision | Events | bearerAuth |  | local | p2_post_admin_organizers_verification_id_decision | events | events |
| GET | /admin/events/review | Events | bearerAuth |  | local | p2_get_admin_events_review | events | events |
| GET | /admin/events/review/{id} | Events | bearerAuth |  | local | p2_get_admin_events_review_id | events | events |
| POST | /admin/events/review/{id}/claim | Events | bearerAuth |  | local | p2_post_admin_events_review_id_claim | events | events |
| POST | /admin/events/review/{id}/decision | Events | bearerAuth |  | local | p2_post_admin_events_review_id_decision | events | events |
| GET | /admin/refunds | Events | bearerAuth |  | local | p2_get_admin_refunds | events | events |
| GET | /admin/refunds/{id} | Events | bearerAuth |  | local | p2_get_admin_refunds_id | events | events |
| POST | /admin/refunds/{id}/claim | Events | bearerAuth |  | local | p2_post_admin_refunds_id_claim | events | events |
| POST | /admin/refunds/{id}/decision | Events | bearerAuth |  | local | p2_post_admin_refunds_id_decision | events | events |
| GET | /admin/disputes | Events | bearerAuth |  | local | p2_get_admin_disputes | events | events |
| GET | /admin/disputes/{id} | Events | bearerAuth |  | local | p2_get_admin_disputes_id | events | events |
| POST | /admin/disputes/{id}/claim | Events | bearerAuth |  | local | p2_post_admin_disputes_id_claim | events | events |
| POST | /admin/disputes/{id}/decision | Events | bearerAuth |  | local | p2_post_admin_disputes_id_decision | events | events |
| GET | /admin/fraud | Events | bearerAuth |  | planned | p2_get_admin_fraud | events | events |
| GET | /admin/fraud/{id} | Events | bearerAuth |  | planned | p2_get_admin_fraud_id | events | events |
| POST | /admin/fraud/{id}/claim | Events | bearerAuth |  | planned | p2_post_admin_fraud_id_claim | events | events |
| POST | /admin/fraud/{id}/decision | Events | bearerAuth |  | planned | p2_post_admin_fraud_id_decision | events | events |
| POST | /admin/organizers/{id}/restrict | Events | bearerAuth |  | local | p2_post_admin_organizers_id_restrict | events | events |
| POST | /admin/organizers/{id}/suspend | Events | bearerAuth |  | local | p2_post_admin_organizers_id_suspend | events | events |
| POST | /admin/organizers/{id}/restore | Events | bearerAuth |  | local | p2_post_admin_organizers_id_restore | events | events |
| POST | /admin/events/{id}/suspend | Events | bearerAuth |  | local | p2_post_admin_events_id_suspend | events | events |
| POST | /admin/events/{id}/restore | Events | bearerAuth |  | local | p2_post_admin_events_id_restore | events | events |
| POST | /admin/events/{id}/cancel | Events | bearerAuth |  | local | p2_post_admin_events_id_cancel | events | events |
| GET | /admin/tickets/{id} | Events | bearerAuth |  | local | p2_get_admin_tickets_id | events | events |
| POST | /admin/tickets/{id}/revoke | Events | bearerAuth |  | local | p2_post_admin_tickets_id_revoke | events | events |
| GET | /admin/events/cancellations | Events | bearerAuth |  | planned | p2_get_admin_events_cancellations | events | events |
| GET | /admin/event-grants | Events | bearerAuth |  | local | p2_get_admin_event_grants | events | events |
| POST | /admin/event-grants | Events | bearerAuth |  | local | p2_post_admin_event_grants | events | events |
| DELETE | /admin/event-grants/{id} | Events | bearerAuth |  | local | p2_delete_admin_event_grants_id | events | events |
| GET | /organizers/{id}/events/{event}/revisions | Events | bearerAuth |  | local | p2_get_organizers_id_events_event_revisions | events | events |
| GET | /organizers/{id}/events/{event}/revisions/{revision} | Events | bearerAuth |  | local | p2_get_organizers_id_events_event_revisions_revision | events | events |

## Finance

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| POST | /orders/{id}/payment | Finance | bearerAuth |  | planned | p2_post_orders_id_payment | finance | finance |
| GET | /me/payments | Finance | bearerAuth |  | planned | p2_get_me_payments | finance | finance |
| GET | /me/payments/{id} | Finance | bearerAuth |  | planned | p2_get_me_payments_id | finance | finance |
| GET | /me/finance/overview | Finance | bearerAuth |  | planned | p2_get_me_finance_overview | finance | finance |
| GET | /me/finance/revenue-history | Finance | bearerAuth |  | planned | p2_get_me_finance_revenue_history | finance | finance |
| GET | /me/finance/payout-eligibility | Finance | bearerAuth |  | planned | p2_get_me_finance_payout_eligibility | finance | finance |
| GET | /me/finance/payout-destinations | Finance | bearerAuth |  | planned | p2_get_me_finance_payout_destinations | finance | finance |
| POST | /me/finance/payout-destinations | Finance | bearerAuth |  | planned | p2_post_me_finance_payout_destinations | finance | finance |
| DELETE | /me/finance/payout-destinations/{id} | Finance | bearerAuth |  | planned | p2_delete_me_finance_payout_destinations_id | finance | finance |
| GET | /me/finance/payouts | Finance | bearerAuth |  | planned | p2_get_me_finance_payouts | finance | finance |
| POST | /me/finance/payouts | Finance | bearerAuth |  | planned | p2_post_me_finance_payouts | finance | finance |
| GET | /me/finance/payouts/{id} | Finance | bearerAuth |  | planned | p2_get_me_finance_payouts_id | finance | finance |
| POST | /me/finance/payouts/{id}/cancel | Finance | bearerAuth |  | planned | p2_post_me_finance_payouts_id_cancel | finance | finance |
| GET | /me/finance/disputes | Finance | bearerAuth |  | planned | p2_get_me_finance_disputes | finance | finance |
| POST | /me/finance/disputes | Finance | bearerAuth |  | planned | p2_post_me_finance_disputes | finance | finance |
| POST | /creators/me/payout-onboarding | Finance | bearerAuth |  | planned | p2_post_creators_me_payout_onboarding | finance | finance |
| GET | /me/finance/allocations | Finance | bearerAuth |  | planned | p2_get_me_finance_allocations | finance | finance |
| GET | /me/finance/allocations/{id} | Finance | bearerAuth |  | planned | p2_get_me_finance_allocations_id | finance | finance |
| GET | /me/finance/statements | Finance | bearerAuth |  | planned | p2_get_me_finance_statements | finance | finance |
| GET | /me/finance/statements/{id} | Finance | bearerAuth |  | planned | p2_get_me_finance_statements_id | finance | finance |
| POST | /webhooks/payments/{provider} | Finance | providerSignature |  | planned | p2_post_webhooks_payments_provider | finance | finance |
| POST | /webhooks/stores/{store} | Finance | providerSignature |  | planned | p2_post_webhooks_stores_store | finance | finance |
| GET | /admin/finance/policies | Finance | bearerAuth |  | planned | p2_get_admin_finance_policies | finance | finance |
| POST | /admin/finance/policies | Finance | bearerAuth |  | planned | p2_post_admin_finance_policies | finance | finance |
| GET | /admin/finance/policies/{id} | Finance | bearerAuth |  | planned | p2_get_admin_finance_policies_id | finance | finance |
| GET | /admin/finance/revenue-records | Finance | bearerAuth |  | planned | p2_get_admin_finance_revenue_records | finance | finance |
| POST | /admin/finance/revenue-records | Finance | bearerAuth |  | planned | p2_post_admin_finance_revenue_records | finance | finance |
| GET | /admin/finance/revenue-records/{id} | Finance | bearerAuth |  | planned | p2_get_admin_finance_revenue_records_id | finance | finance |
| GET | /admin/finance/reconciliation/exceptions | Finance | bearerAuth |  | planned | p2_get_admin_finance_reconciliation_exceptions | finance | finance |
| POST | /admin/finance/reconciliation/exceptions | Finance | bearerAuth |  | planned | p2_post_admin_finance_reconciliation_exceptions | finance | finance |
| GET | /admin/finance/reconciliation/exceptions/{id} | Finance | bearerAuth |  | planned | p2_get_admin_finance_reconciliation_exceptions_id | finance | finance |
| GET | /admin/finance/allocation-runs | Finance | bearerAuth |  | planned | p2_get_admin_finance_allocation_runs | finance | finance |
| POST | /admin/finance/allocation-runs | Finance | bearerAuth |  | planned | p2_post_admin_finance_allocation_runs | finance | finance |
| GET | /admin/finance/allocation-runs/{id} | Finance | bearerAuth |  | planned | p2_get_admin_finance_allocation_runs_id | finance | finance |
| GET | /admin/finance/holds | Finance | bearerAuth |  | planned | p2_get_admin_finance_holds | finance | finance |
| POST | /admin/finance/holds | Finance | bearerAuth |  | planned | p2_post_admin_finance_holds | finance | finance |
| GET | /admin/finance/holds/{id} | Finance | bearerAuth |  | planned | p2_get_admin_finance_holds_id | finance | finance |
| GET | /admin/finance/adjustments | Finance | bearerAuth |  | planned | p2_get_admin_finance_adjustments | finance | finance |
| POST | /admin/finance/adjustments | Finance | bearerAuth |  | planned | p2_post_admin_finance_adjustments | finance | finance |
| GET | /admin/finance/adjustments/{id} | Finance | bearerAuth |  | planned | p2_get_admin_finance_adjustments_id | finance | finance |
| GET | /admin/finance/payouts | Finance | bearerAuth |  | planned | p2_get_admin_finance_payouts | finance | finance |
| GET | /admin/finance/payouts/{id} | Finance | bearerAuth |  | planned | p2_get_admin_finance_payouts_id | finance | finance |
| GET | /admin/finance/payout-batches | Finance | bearerAuth |  | planned | p2_get_admin_finance_payout_batches | finance | finance |
| POST | /admin/finance/payout-batches | Finance | bearerAuth |  | planned | p2_post_admin_finance_payout_batches | finance | finance |
| GET | /admin/finance/payout-batches/{id} | Finance | bearerAuth |  | planned | p2_get_admin_finance_payout_batches_id | finance | finance |
| GET | /admin/finance/freeze | Finance | bearerAuth |  | planned | p2_get_admin_finance_freeze | finance | finance |
| POST | /admin/finance/freeze | Finance | bearerAuth |  | planned | p2_post_admin_finance_freeze | finance | finance |
| GET | /admin/finance/freeze/{id} | Finance | bearerAuth |  | planned | p2_get_admin_finance_freeze_id | finance | finance |
| GET | /admin/finance/grants | Finance | bearerAuth |  | local | p2_get_admin_finance_grants | finance | finance |
| POST | /admin/finance/grants | Finance | bearerAuth |  | local | p2_post_admin_finance_grants | finance | finance |
| GET | /admin/finance/grant-changes | Finance | bearerAuth |  | local | p2_get_admin_finance_grant_changes | finance | finance |
| POST | /admin/finance/grant-changes/{id}/decision | Finance | bearerAuth |  | local | p2_post_admin_finance_grant_changes_id_decision | finance | finance |
| GET | /admin/finance/periods | Finance | bearerAuth |  | local | p2_get_admin_finance_periods | finance | finance |
| GET | /admin/finance/grants/{id} | Finance | bearerAuth |  | planned | p2_get_admin_finance_grants_id | finance | finance |
| GET | /admin/finance/disputes | Finance | bearerAuth |  | planned | p2_get_admin_finance_disputes | finance | finance |
| GET | /admin/finance/disputes/{id} | Finance | bearerAuth |  | planned | p2_get_admin_finance_disputes_id | finance | finance |
| POST | /admin/finance/policies/{id}/submit | Finance | bearerAuth |  | planned | p2_post_admin_finance_policies_id_submit | finance | finance |
| POST | /admin/finance/policies/{id}/approval | Finance | bearerAuth |  | planned | p2_post_admin_finance_policies_id_approval | finance | finance |
| POST | /admin/finance/revenue-records/{id}/approval | Finance | bearerAuth |  | planned | p2_post_admin_finance_revenue_records_id_approval | finance | finance |
| POST | /admin/finance/reconciliation/run | Finance | bearerAuth |  | planned | p2_post_admin_finance_reconciliation_run | finance | finance |
| POST | /admin/finance/reconciliation/exceptions/{id}/resolve | Finance | bearerAuth |  | planned | p2_post_admin_finance_reconciliation_exceptions_id_resolve | finance | finance |
| POST | /admin/finance/periods/{id}/close-request | Finance | bearerAuth |  | local | p2_post_admin_finance_periods_id_close_request | finance | finance |
| POST | /admin/finance/periods/{id}/close-approval | Finance | bearerAuth |  | local | p2_post_admin_finance_periods_id_close_approval | finance | finance |
| POST | /admin/finance/allocation-runs/{id}/approval | Finance | bearerAuth |  | planned | p2_post_admin_finance_allocation_runs_id_approval | finance | finance |
| POST | /admin/finance/holds/{id}/release-request | Finance | bearerAuth |  | planned | p2_post_admin_finance_holds_id_release_request | finance | finance |
| POST | /admin/finance/holds/{id}/release-approval | Finance | bearerAuth |  | planned | p2_post_admin_finance_holds_id_release_approval | finance | finance |
| POST | /admin/finance/adjustments/{id}/approval | Finance | bearerAuth |  | planned | p2_post_admin_finance_adjustments_id_approval | finance | finance |
| POST | /admin/finance/adjustments/{id}/post | Finance | bearerAuth |  | planned | p2_post_admin_finance_adjustments_id_post | finance | finance |
| POST | /admin/finance/payout-batches/{id}/approve | Finance | bearerAuth |  | planned | p2_post_admin_finance_payout_batches_id_approve | finance | finance |
| POST | /admin/finance/payout-batches/{id}/release | Finance | bearerAuth |  | planned | p2_post_admin_finance_payout_batches_id_release | finance | finance |
| POST | /admin/finance/freeze/{id}/lift-request | Finance | bearerAuth |  | planned | p2_post_admin_finance_freeze_id_lift_request | finance | finance |
| POST | /admin/finance/freeze/{id}/lift-approval | Finance | bearerAuth |  | planned | p2_post_admin_finance_freeze_id_lift_approval | finance | finance |
| POST | /admin/finance/grants/{id}/approve | Finance | bearerAuth |  | planned | p2_post_admin_finance_grants_id_approve | finance | finance |
| POST | /admin/finance/grants/{id}/revoke | Finance | bearerAuth |  | planned | p2_post_admin_finance_grants_id_revoke | finance | finance |
| GET | /admin/finance/statements/{id} | Finance | bearerAuth |  | planned | p2_get_admin_finance_statements_id | finance | finance |
| GET | /admin/finance/audit/ledger-verification | Finance | bearerAuth |  | planned | p2_get_admin_finance_audit_ledger_verification | finance | finance |
| GET | /admin/finance/audit/sod-report | Finance | bearerAuth |  | planned | p2_get_admin_finance_audit_sod_report | finance | finance |
| PUT | /admin/payments/switches | Finance | bearerAuth |  | planned | p2_put_admin_payments_switches | finance | finance |
| POST | /internal/finance/payment-intents | Finance | serviceIdentity |  | local | p2_post_internal_finance_payment_intents | finance | finance |
| POST | /internal/finance/refund-requests | Finance | serviceIdentity |  | local | p2_post_internal_finance_refund_requests | finance | finance |
| POST | /internal/finance/billing-facts | Finance | serviceIdentity |  | planned | p2_post_internal_finance_billing_facts | finance | finance |
| GET | /internal/events/refund-requests/{id} | Finance | serviceIdentity |  | local | p2_get_events_p2refundrequestsnapshot | events | finance |

## Identity

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| POST | /auth/register | Identity | anonymous |  | local | post__auth_register | identity |  |
| POST | /auth/verification/resend | Identity | anonymous |  | local | resendEmailVerification | identity |  |
| POST | /auth/verify | Identity | anonymous |  | local | post__auth_verify | identity |  |
| POST | /auth/password/reset-request | Identity | anonymous |  | local | requestPasswordReset | identity |  |
| POST | /auth/password/reset | Identity | anonymous |  | local | resetPassword | identity |  |
| POST | /auth/login | Identity | anonymous |  | local | post__auth_login | identity |  |
| POST | /auth/mfa/verify | Identity | anonymous |  | staging-gated | post__auth_mfa_verify | identity |  |
| POST | /auth/refresh | Identity | anonymous |  | local | post__auth_refresh | identity |  |
| POST | /auth/privacy-recovery | Identity | anonymous |  | local | recoverPrivacyRequest | identity | account_management |
| POST | /auth/logout | Identity | anonymous |  | local | post__auth_logout | identity |  |
| GET | /me/preferences | Identity | bearerAuth |  | local | getMyPreferences | identity |  |
| PATCH | /me/preferences | Identity | bearerAuth |  | local | updateMyPreferences | identity |  |
| GET | /me/privacy-requests | Identity | bearerAuth |  | local | listMyPrivacyRequests | identity |  |
| POST | /me/privacy-requests | Identity | bearerAuth |  | local | requestMyPrivacyAction | identity |  |
| POST | /me/privacy-requests/{request_id}/export | Identity | bearerAuth |  | local | retrieveMyAccessExport | identity | account_management |
| POST | /me/reauthenticate | Identity | bearerAuth |  | local | reauthenticateMyAccount | identity |  |
| GET | /legal/terms | Identity | anonymous |  | local | getTermsOfService | identity |  |
| GET | /legal/privacy | Identity | anonymous |  | local | getPrivacyNotice | identity |  |
| GET | /legal/marketing | Identity | anonymous |  | local | getMarketingConsentText | identity |  |
| GET | /me/legal | Identity | bearerAuth |  | local | getLegalAcceptance | identity |  |
| POST | /me/legal | Identity | bearerAuth |  | local | acceptLegalDocuments | identity |  |
| PUT | /me/marketing-consent | Identity | bearerAuth |  | local | setMarketingConsent | identity |  |
| POST | /me/step-up | Identity | bearerAuth |  | local | obtainStepUpProof | identity |  |
| GET | /me/sessions | Identity | bearerAuth |  | local | listMySessions | identity |  |
| PATCH | /me/password | Identity | bearerAuth |  | local | changeMyPassword | identity |  |
| DELETE | /me/sessions/{session_id} | Identity | bearerAuth |  | local | revokeMySession | identity |  |
| GET | /me | Identity | bearerAuth |  | local | get__me | identity |  |
| PATCH | /me | Identity | bearerAuth |  | local | updateMyProfile | identity |  |
| GET | /admin/moderator-invitations | Identity | bearerAuth |  | local | get_admin_moderator_invitations | identity |  |
| POST | /admin/moderator-invitations | Identity | bearerAuth |  | local | post_admin_moderator_invitations | identity |  |
| POST | /admin/moderator-invitations/{invitation_id}/revoke | Identity | bearerAuth |  | local | post_admin_moderator_invitation_revoke | identity |  |
| POST | /auth/moderator-invitations/setup | Identity | anonymous |  | local | post_auth_moderator_invitation_setup | identity |  |
| POST | /auth/moderator-invitations/complete | Identity | anonymous |  | local | post_auth_moderator_invitation_complete | identity |  |
| POST | /internal/auth/moderator-invitations | Identity | internalCaller + internalTimestamp + internalNonce + internalSignature |  | local | post_internal_auth_moderator_invitations | identity |  |
| POST | /internal/auth/moderator-invitations/setup | Identity | internalCaller + internalTimestamp + internalNonce + internalSignature |  | local | post_internal_auth_moderator_invitations_setup | identity |  |
| POST | /internal/auth/moderator-invitations/complete | Identity | internalCaller + internalTimestamp + internalNonce + internalSignature |  | local | post_internal_auth_moderator_invitations_complete | identity |  |
| GET | /me/profile-photo | Identity | bearerAuth | viewer, creator | local | get_own_profile_photo | identity | profile_photos |
| PUT | /me/profile-photo | Identity | bearerAuth | viewer, creator | local | put_own_profile_photo | identity | profile_photos |
| DELETE | /me/profile-photo | Identity | bearerAuth | viewer, creator | local | delete_own_profile_photo | identity | profile_photos |
| GET | /profile-photos/{photo_id} | Identity | bearerAuth | viewer, creator | local | get_profile_photo_link | identity | profile_photos |

## Internal Events

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| POST | /internal/security-events | Internal Events | internalCaller + internalTimestamp + internalNonce + internalSignature |  | local | ingestAuditEvent | audit |  |
| POST | /internal/engagement/views-snapshots/{id} | Internal Events | serviceIdentity |  | local | p2_post_internal_engagement_views_snapshots_id | engagement | points |
| POST | /internal/finance/notification-context/{resource_id} | Internal Events | serviceIdentity |  | local | p2_notification_context_finance | finance | notifications |
| POST | /internal/events/notification-context/{resource_id} | Internal Events | serviceIdentity |  | planned | p2_notification_context_events | events | notifications |
| POST | /internal/advertising/notification-context/{resource_id} | Internal Events | serviceIdentity |  | planned | p2_notification_context_advertising | advertising | notifications |
| POST | /internal/engagement/notification-context/{resource_id} | Internal Events | serviceIdentity |  | local | p2_notification_context_engagement | engagement | notifications |
| POST | /internal/moderation/notification-context/{resource_id} | Internal Events | serviceIdentity |  | planned | p2_notification_context_moderation | moderation | notifications |
| POST | /internal/content/notification-context/{resource_id} | Internal Events | serviceIdentity |  | planned | p2_notification_context_content | content | notifications |
| POST | /internal/creators/notification-context/{resource_id} | Internal Events | serviceIdentity |  | planned | p2_notification_context_creators | creators | notifications |
| POST | /internal/business/notification-context/{resource_id} | Internal Events | serviceIdentity |  | planned | p2_notification_context_business | business | notifications |
| POST | /internal/identity/notification-context/{resource_id} | Internal Events | serviceIdentity |  | planned | p2_notification_context_identity | identity | notifications |

## Moderation

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| POST | /reports | Moderation | bearerAuth | viewer, creator, moderator, administrator | local | post__reports | moderation | moderation |
| GET | /me/reports | Moderation | bearerAuth | viewer, creator, moderator, administrator | local | get_own_reports | moderation | moderation |
| GET | /me/reports/{report_id} | Moderation | bearerAuth | viewer, creator, moderator, administrator | local | get_own_report | moderation | moderation |
| GET | /me/appeals | Moderation | bearerAuth | viewer, creator | local | get_own_appeals | moderation | moderation |
| GET | /me/appeals/{appeal_id} | Moderation | bearerAuth | viewer, creator | local | get_own_appeal | moderation | moderation |
| GET | /moderation/reports | Moderation | bearerAuth | moderator, administrator | local | get__moderation_reports | moderation | moderation |
| POST | /moderation/reports/{report_id}/decisions | Moderation | bearerAuth | moderator, administrator | local | post__moderation_reports_report_id_decisions | moderation | moderation |
| GET | /moderation/videos | Moderation | bearerAuth | moderator, administrator | local | get_pilot_video_review_queue | moderation | moderation |
| POST | /moderation/videos/{video_id}/decisions | Moderation | bearerAuth | moderator, administrator | local | post_pilot_video_decision | moderation | moderation |
| GET | /moderation/edits | Moderation | bearerAuth | moderator, administrator | local | get_video_edit_review_queue | moderation | moderation |
| GET | /moderation/edits/{revision_id} | Moderation | bearerAuth | moderator, administrator | local | get_video_edit_review_detail | moderation | moderation |
| POST | /moderation/edits/{revision_id}/decisions | Moderation | bearerAuth | moderator, administrator | local | post_video_edit_decision | moderation | moderation |
| POST | /videos/{video_id}/appeals | Moderation | bearerAuth | viewer, creator | local | post_pilot_video_appeal | moderation | moderation |
| GET | /moderation/photos | Moderation | bearerAuth | moderator, administrator | local | get_profile_photo_review_queue | moderation | profile_photos |
| GET | /moderation/photos/{photo_id} | Moderation | bearerAuth | moderator, administrator | local | get_profile_photo_review_detail | moderation | profile_photos |
| POST | /moderation/photos/{photo_id}/decisions | Moderation | bearerAuth | moderator, administrator | local | post_profile_photo_decision | moderation | profile_photos |
| GET | /moderation/appeals | Moderation | bearerAuth | moderator, administrator | local | get_pilot_appeal_queue | moderation | moderation |
| POST | /moderation/appeals/{appeal_id}/decisions | Moderation | bearerAuth | moderator, administrator | local | post_pilot_appeal_decision | moderation | moderation |
| GET | /creators/me/videos/{video_id}/notice | Moderation | bearerAuth | creator | local | getOwnVideoNotice | moderation | moderation |
| GET | /me/standing | Moderation | bearerAuth |  | local | getOwnStanding | moderation | moderation |
| GET | /moderation/videos/{video_id} | Moderation | bearerAuth | moderator, administrator | local | get_reviewer_videos_detail | moderation | moderation |
| GET | /moderation/reports/{report_id} | Moderation | bearerAuth | moderator, administrator | local | get_reviewer_reports_detail | moderation | moderation |
| GET | /moderation/appeals/{appeal_id} | Moderation | bearerAuth | moderator, administrator | local | get_reviewer_appeals_detail | moderation | moderation |
| GET | /moderation/previews/{preview_id} | Moderation | bearerAuth | moderator, administrator | local | get_reviewer_preview | moderation | moderation |
| POST | /copyright/reports | Moderation | bearerAuth | viewer, creator, moderator, administrator | local | post_copyright_report | moderation | moderation |
| POST | /videos/{video_id}/counter-notices | Moderation | bearerAuth | creator | local | post_copyright_counter_notice | moderation | moderation |
| GET | /creators/me/copyright | Moderation | bearerAuth | creator | local | get_own_copyright_strikes | moderation | moderation |

## Notifications

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GET | /me/notifications | Notifications | bearerAuth |  | local | p2_get_me_notifications | identity | notifications |
| GET | /me/notifications/unread-count | Notifications | bearerAuth |  | local | p2_get_me_notifications_unread_count | identity | notifications |
| POST | /me/notifications/{id}/read | Notifications | bearerAuth |  | local | p2_post_me_notifications_id_read | identity | notifications |
| POST | /me/notifications/read-all | Notifications | bearerAuth |  | local | p2_post_me_notifications_read_all | identity | notifications |
| GET | /me/notifications/{id} | Notifications | bearerAuth |  | local | p2_get_me_notifications_id | identity | notifications |
| DELETE | /me/notifications/{id} | Notifications | bearerAuth |  | local | p2_delete_me_notifications_id | identity | notifications |
| GET | /me/notification-preferences | Notifications | bearerAuth |  | local | p2_get_me_notification_preferences | identity | notifications |
| PUT | /me/notification-preferences | Notifications | bearerAuth |  | local | p2_put_me_notification_preferences | identity | notifications |
| POST | /me/devices | Notifications | bearerAuth |  | local | p2_post_me_devices | identity | notifications |
| DELETE | /me/devices/{device_id} | Notifications | bearerAuth |  | local | p2_delete_me_devices_device_id | identity | notifications |
| GET | /me/consents | Notifications | bearerAuth |  | local | p2_get_me_consents | identity | notifications |
| PUT | /me/consents/{purpose} | Notifications | bearerAuth |  | local | p2_put_me_consents_purpose | identity | notifications |
| GET | /admin/notifications/metrics | Notifications | bearerAuth |  | local | p2_get_admin_notifications_metrics | identity | notifications |
| PUT | /admin/notifications/templates/{key} | Notifications | bearerAuth |  | local | p2_put_admin_notifications_templates_key | identity | notifications |
| PUT | /admin/notifications/channels/{key} | Notifications | bearerAuth |  | local | p2_put_admin_notifications_channels_key | identity | notifications |

## Operations

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GET | /app/compatibility | Operations | anonymous |  | local | getAppCompatibility | gateway |  |
| GET | /health/live | Operations | anonymous |  | unmarked | get__health_live | gateway |  |
| GET | /health/ready | Operations | anonymous |  | unmarked | get__health_ready | gateway |  |
| POST | /admin/event-replay | Operations | bearerAuth |  | local | post__admin_event_replay | gateway |  |

## Points

| Method | Path | Tag | Auth | Roles | Implementation | operationId | Owner | Capability |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GET | /creators/me/points | Points | bearerAuth |  | local | get__creators_me_points | points | points |
| GET | /creators/me/points/entries | Points | bearerAuth |  | local | get__creators_me_points_entries | points | points |
| GET | /creators/me/points/entries/{entry_id} | Points | bearerAuth |  | local | getOwnPointsEntry | points | points |
| GET | /internal/points/eligible-snapshots/{id} | Points | serviceIdentity |  | planned | p2_get_internal_points_eligible_snapshots_id | points | points |
| GET | /internal/advertising/billable-fact-sets/{id} | Points | serviceIdentity |  | planned | p2_get_advertising_p2billablefactset | advertising | finance |
| GET | /internal/events/order-pricing/{id} | Points | serviceIdentity |  | local | p2_get_events_p2orderpricingsnapshot | events | finance |
| GET | /internal/creators/eligibility-snapshots/{id} | Points | serviceIdentity |  | planned | p2_get_creators_p2creatorseligibilitysnapshot | creators | finance |
| GET | /internal/business/eligibility-snapshots/{id} | Points | serviceIdentity |  | planned | p2_get_business_p2businesseligibilitysnapshot | business | finance |
| GET | /internal/identity/financial-eligibility/{id} | Points | serviceIdentity |  | planned | p2_get_identity_p2financialeligibilityassertion | identity | finance |

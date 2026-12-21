# Administrator and moderator dashboard inventory (generated)

Source: `apps/web_django/web/urls.py`. 79 route declarations (some are generated in loops over a kind), 68 templates. Static declarations are not evidence of implemented journeys, route security, deployment or acceptance. Loop placeholders below are declarations, not expanded URLs. The console is reserved for administrators and moderators. Route-security checks are in `apps/web_django/tests/test_route_security_matrix.py`; consult exact-revision results for authentication, MFA, object authorization and CSRF evidence.

| Path | Route name | View |
| --- | --- | --- |
| /health/live |  | require_GET |
| /static/<path:asset> |  | views.static_asset |
| / |  | views.root |
| /moderator/ |  | RedirectView.as_view |
| /dashboard/ |  | RedirectView.as_view |
| /login/ |  | views.login |
| /login/mfa/ |  | views.login_mfa |
| /moderator-invitation/ |  | invitation_views.accept |
| /moderator-invitation/qr/ |  | invitation_views.enrollment_qr |
| /moderator-invitation/key/ |  | invitation_views.enrollment_key |
| /admin/team/ |  | invitation_views.team |
| /admin/creators/ |  | creator_views.creators |
| /admin/rights-holders/ |  | rights_holder_views.rights_holders |
| /admin/privacy-requests/ |  | privacy_views.privacy_requests |
| /admin/event-replay/ |  | event_replay_views.event_replay |
| /admin/moderation/photos/ |  | photo_views.queue |
| /admin/moderation/photos/<uuid:target_id>/ |  | photo_views.photo |
| /admin/moderation/comments/ |  | comment_views.queue |
| /admin/moderation/comments/appeals/ |  | comment_views.queue |
| /admin/moderation/comments/reports/<uuid:target_id>/ |  | comment_views.report |
| /admin/moderation/comments/appeals/<uuid:target_id>/decision/ |  | comment_views.appeal |
| /admin/accounts/<uuid:target_id>/holds/ |  | privacy_views.account_holds |
| /admin/creators/measures/ |  | restriction_views.find |
| /admin/creators/measures/appeals/ |  | restriction_views.appeals |
| /admin/creators/<uuid:target_id>/measures/ |  | restriction_views.creator |
| /admin/business/ |  | business_views.overview |
| /admin/business/categories/ |  | business_views.categories |
| /admin/business/access/ |  | business_views.grants |
| /admin/ |  | views.dashboard |
| /admin/moderation/previews/<uuid:preview_id>/ |  | views.reviewer_preview |
| /admin/fraud/ |  | views.fraud_holds |
| /admin/finance/ |  | finance_views.overview |
| /admin/finance/grants/ |  | finance_views.grants |
| /admin/finance/grant-changes/ |  | finance_views.grant_changes |
| /admin/finance/grant-changes/<uuid:target_id>/decision/ |  | finance_views.grant_change_decision |
| /admin/finance/periods/ |  | finance_views.periods |
| /admin/finance/periods/<uuid:target_id>/close/ |  | finance_views.period_close |
| /admin/finance/journals/ |  | planned_views.planned |
| /admin/finance/allocation-runs/ |  | planned_views.planned |
| /admin/finance/reconciliation/ |  | planned_views.planned |
| /admin/events/refunds/ |  | event_views.refunds |
| /admin/events/refunds/<uuid:target_id>/ |  | events_admin_views.case |
| /admin/events/tickets/revocation/ |  | event_views.ticket_revocation |
| /admin/events/tickets/<uuid:target_id>/ |  | event_views.ticket |
| /admin/events/ |  | events_admin_views.hub |
| /admin/events/disputes/ |  | events_admin_views.queue |
| /admin/events/disputes/<uuid:target_id>/ |  | events_admin_views.case |
| /admin/events/organizers/verification/ |  | events_admin_views.queue |
| /admin/events/organizers/verification/<uuid:target_id>/ |  | events_admin_views.case |
| /admin/events/review/ |  | events_admin_views.queue |
| /admin/events/review/<uuid:target_id>/ |  | events_admin_views.case |
| /admin/events/enforcement/ |  | events_admin_views.enforcement |
| /admin/events/grants/ |  | events_admin_views.grants |
| /admin/advertising/ |  | advertising_views.hub |
| /admin/advertising/advertisers/verification/ |  | advertising_views.queue |
| /admin/advertising/advertisers/verification/<uuid:target_id>/ |  | advertising_views.case |
| /admin/advertising/campaigns/review/ |  | advertising_views.queue |
| /admin/advertising/campaigns/review/<uuid:target_id>/ |  | advertising_views.case |
| /admin/advertising/creatives/review/ |  | advertising_views.queue |
| /admin/advertising/creatives/review/<uuid:target_id>/ |  | advertising_views.case |
| /admin/advertising/enforcement/ |  | advertising_views.enforcement |
| /admin/advertising/grants/ |  | advertising_views.grants |
| /admin/notifications/ |  | notification_views.notifications |
| /admin/advertising/fraud/ |  | planned_views.planned |
| /admin/points/ |  | views.points |
| /admin/audit/ |  | views.audit |
| /admin/account/ |  | views.account |
| /admin/account/profile/ |  | views.profile_edit |
| /admin/account/password/ |  | views.password_change |
| /admin/account/sessions/ |  | views.sessions |
| /admin/account/sessions/<uuid:session_id>/revoke/ |  | views.revoke_session |
| /admin/logout/ |  | views.logout |
| /admin/moderation/{kind}/ |  | views.moderation_queue |
| /admin/moderation/{kind}/<uuid:target_id>/ |  | views.moderation_detail |
| /admin/moderation/{kind}/<uuid:target_id>/assignments/ |  | assignment_views.assign |
| /admin/moderation/edits/ |  | edit_views.queue |
| /admin/moderation/edits/<uuid:target_id>/ |  | edit_views.detail |
| /admin/business/{kind}/ |  | business_views.queue |
| /admin/business/{kind}/<uuid:target_id>/ |  | business_views.detail |

## Templates

account.html, account_form.html, account_holds.html, admin_nav.html, audit.html, base.html, base_admin.html, business_categories.html, business_confirm.html, business_decision_form.html, business_grants.html, business_overview.html, business_profile.html, business_queue.html, business_report.html, business_result.html, business_tabs.html, business_verification.html, comment_confirm.html, comment_queue.html, comment_report.html, comment_result.html, creator_confirm.html, creator_revoke_confirm.html, creators.html, dashboard.html, decision_confirm.html, decision_result.html, edit_detail.html, edit_list.html, edit_result.html, event_replay.html, events_refunds.html, events_refused.html, events_ticket.html, events_ticket_revocation.html, finance_grant_changes.html, finance_grants.html, finance_overview.html, finance_periods.html, finance_tabs.html, form.html, fraud.html, icon.html, measures_appeals.html, measures_creator.html, measures_find.html, moderation_detail.html, moderation_list.html, moderator_invitation.html, notifications_admin.html, photo_queue.html, photo_review.html, planned.html, points_review.html, privacy_requests.html, rights_holders.html, sessions.html, staff_case.html, staff_confirm.html, staff_enforcement.html, staff_grants.html, staff_hub.html, staff_queue.html, staff_value.html, status.html, team.html, unavailable.html

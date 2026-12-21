from django.urls import path
from django.views.generic import RedirectView
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from . import views
from . import invitation_views
from . import assignment_views
from . import business_views
from . import creator_views
from . import edit_views
from . import restriction_views
from . import privacy_views, rights_holder_views, event_replay_views, comment_views, photo_views, planned_views
from . import advertising_views, event_views, events_admin_views, finance_views
from . import notification_views

handler400 = views.error_400
handler403 = views.error_403
handler404 = views.error_404
handler500 = views.error_500

urlpatterns = [
    path("health/live", require_GET(lambda request: JsonResponse({"status": "ok"})), name="web-liveness"),
    path("static/<path:asset>", views.static_asset, name="web-static"),
    path("", views.root, name="root"),
    # Natural addresses people try; the console itself lives under /admin/.
    path("moderator/", RedirectView.as_view(pattern_name="dashboard"), name="moderator-home"),
    path("dashboard/", RedirectView.as_view(pattern_name="dashboard"), name="dashboard-alias"),
    path("login/", views.login, name="login"),
    path("login/mfa/", views.login_mfa, name="login-mfa"),
    path("moderator-invitation/", invitation_views.accept, name="moderator-invitation"),
    path("moderator-invitation/qr/", invitation_views.enrollment_qr, name="moderator-invitation-qr"),
    path("moderator-invitation/key/", invitation_views.enrollment_key, name="moderator-invitation-key"),
    path("admin/team/", invitation_views.team, name="team"),
    path("admin/creators/", creator_views.creators, name="creators"),
    path("admin/rights-holders/", rights_holder_views.rights_holders, name="rights-holders"),
    path("admin/privacy-requests/", privacy_views.privacy_requests, name="privacy-requests"),
    path("admin/event-replay/", event_replay_views.event_replay, name="event-replay"),
    # FP-CM comment moderation (CM-R-020); the Gateway's comments capability gates every call behind it.
    path("admin/moderation/photos/", photo_views.queue, name="photo-queue"),
    path("admin/moderation/photos/<uuid:target_id>/", photo_views.photo, name="photo-review"),
    path("admin/moderation/comments/", comment_views.queue, {"kind": "reports"}, name="comment-reports"),
    path("admin/moderation/comments/appeals/", comment_views.queue, {"kind": "appeals"}, name="comment-appeals"),
    path("admin/moderation/comments/reports/<uuid:target_id>/", comment_views.report, name="comment-report"),
    path("admin/moderation/comments/appeals/<uuid:target_id>/decision/", comment_views.appeal,
         name="comment-appeal"),
    path("admin/accounts/<uuid:target_id>/holds/", privacy_views.account_holds, name="account-holds"),
    path("admin/creators/measures/", restriction_views.find, name="creator-measures-find"),
    path("admin/creators/measures/appeals/", restriction_views.appeals, name="creator-measure-appeals"),
    path("admin/creators/<uuid:target_id>/measures/", restriction_views.creator, name="creator-measures"),
    path("admin/business/", business_views.overview, name="business"),
    path("admin/business/categories/", business_views.categories, name="business-categories"),
    path("admin/business/access/", business_views.grants, name="business-grants"),
    path("admin/", views.dashboard, name="dashboard"),
    path("admin/moderation/previews/<uuid:preview_id>/", views.reviewer_preview, name="reviewer-preview"),
    path("admin/fraud/", views.fraud_holds, name="fraud"),
    # C2 Finance console (#317, audit WC-02): administrator only. Grants and period close over the Gateway's
    # `/admin/finance/*` routes, writes with Identity step-up; the other pages stay "not available" until their reads exist.
    path("admin/finance/", finance_views.overview, name="finance"),
    path("admin/finance/grants/", finance_views.grants, name="finance-grants"),
    path("admin/finance/grant-changes/", finance_views.grant_changes, name="finance-grant-changes"),
    path("admin/finance/grant-changes/<uuid:target_id>/decision/", finance_views.grant_change_decision,
         name="finance-grant-change-decision"),
    path("admin/finance/periods/", finance_views.periods, name="finance-periods"),
    path("admin/finance/periods/<uuid:target_id>/close/", finance_views.period_close, name="finance-period-close"),
    path("admin/finance/journals/", planned_views.planned, {"page": "finance-journals"}, name="finance-journals"),
    path("admin/finance/allocation-runs/", planned_views.planned, {"page": "finance-allocation-runs"},
         name="finance-allocation-runs"),
    path("admin/finance/reconciliation/", planned_views.planned, {"page": "finance-reconciliation"},
         name="finance-reconciliation"),
    # C2 Events review pages (#317): read-only, over the Events staff reads the Gateway serves (DOC-205 `local`).
    path("admin/events/refunds/", event_views.refunds, name="events-refunds"),
    path("admin/events/refunds/<uuid:target_id>/", events_admin_views.case, {"review": "refunds"},
         name="events-refund"),
    path("admin/events/tickets/revocation/", event_views.ticket_revocation, name="events-ticket-revocation"),
    path("admin/events/tickets/<uuid:target_id>/", event_views.ticket, name="events-ticket"),
    # Events administration (audit WC-04, WC-05): review queues with claim and decision, enforcement and grants
    # over the Gateway's `event_admin` routes; step-up writes take an Identity proof for the exact command.
    path("admin/events/", events_admin_views.hub, name="events"),
    path("admin/events/disputes/", events_admin_views.queue, {"review": "disputes"}, name="events-disputes"),
    path("admin/events/disputes/<uuid:target_id>/", events_admin_views.case, {"review": "disputes"},
         name="events-dispute"),
    path("admin/events/organizers/verification/", events_admin_views.queue, {"review": "verification"},
         name="events-organizer-verification"),
    path("admin/events/organizers/verification/<uuid:target_id>/", events_admin_views.case,
         {"review": "verification"}, name="events-organizer-verification-case"),
    path("admin/events/review/", events_admin_views.queue, {"review": "review"}, name="events-review"),
    path("admin/events/review/<uuid:target_id>/", events_admin_views.case, {"review": "review"},
         name="events-review-case"),
    path("admin/events/enforcement/", events_admin_views.enforcement, name="events-enforcement"),
    path("admin/events/grants/", events_admin_views.grants, name="events-grants"),
    # Advertising administration (audit WC-06): review queues, enforcement with step-up, and grants, over the
    # Gateway's `advertising_admin` routes. Ad fraud signals stay "not available" until their Gateway reads exist.
    path("admin/advertising/", advertising_views.hub, name="advertising"),
    path("admin/advertising/advertisers/verification/", advertising_views.queue, {"review": "verification"},
         name="advertising-verification"),
    path("admin/advertising/advertisers/verification/<uuid:target_id>/", advertising_views.case,
         {"review": "verification"}, name="advertising-verification-case"),
    path("admin/advertising/campaigns/review/", advertising_views.queue, {"review": "campaigns"},
         name="advertising-campaigns"),
    path("admin/advertising/campaigns/review/<uuid:target_id>/", advertising_views.case, {"review": "campaigns"},
         name="advertising-campaign"),
    path("admin/advertising/creatives/review/", advertising_views.queue, {"review": "creatives"},
         name="advertising-creatives"),
    path("admin/advertising/creatives/review/<uuid:target_id>/", advertising_views.case, {"review": "creatives"},
         name="advertising-creative"),
    path("admin/advertising/enforcement/", advertising_views.enforcement, name="advertising-enforcement"),
    path("admin/advertising/grants/", advertising_views.grants, name="advertising-grants"),
    # Notification administration (audit WC-07): administrators only; template and channel changes with step-up.
    path("admin/notifications/", notification_views.notifications, name="notifications"),
    path("admin/advertising/fraud/", planned_views.planned, {"page": "advertising-fraud"}, name="advertising-fraud"),
    path("admin/points/", views.points, name="points"),
    path("admin/audit/", views.audit, name="audit"),
    path("admin/account/", views.account, name="account"),
    path("admin/account/profile/", views.profile_edit, name="profile-edit"),
    path("admin/account/password/", views.password_change, name="password-change"),
    path("admin/account/sessions/", views.sessions, name="sessions"),
    path("admin/account/sessions/<uuid:session_id>/revoke/", views.revoke_session, name="revoke-session"),
    path("admin/logout/", views.logout, name="logout"),
]
for kind in ("videos", "reports", "appeals"):
    urlpatterns += [
        path(f"admin/moderation/{kind}/", views.moderation_queue, {"kind": kind}, name=f"moderation-{kind}"),
        path(f"admin/moderation/{kind}/<uuid:target_id>/", views.moderation_detail,
             {"kind": kind}, name=f"moderation-{kind}-detail"),
        path(f"admin/moderation/{kind}/<uuid:target_id>/assignments/", assignment_views.assign,
             {"kind": kind}, name=f"moderation-{kind}-assign"),
    ]
urlpatterns += [
    path("admin/moderation/edits/", edit_views.queue, name="moderation-edits"),
    path("admin/moderation/edits/<uuid:target_id>/", edit_views.detail, name="moderation-edits-detail"),
]
for kind in ("verifications", "profiles", "reports"):
    urlpatterns += [
        path(f"admin/business/{kind}/", business_views.queue, {"kind": kind}, name=f"business-{kind}"),
        path(f"admin/business/{kind}/<uuid:target_id>/", business_views.detail, {"kind": kind},
             name=f"business-{kind}-detail"),
    ]

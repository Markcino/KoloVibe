from django.conf import settings
from django.urls import path
from django.http import JsonResponse
from .health import liveness
from .producer_replay import replay as replay_event

urlpatterns = [
    path("health/live", liveness, name="liveness"),
    path("internal/probe", lambda request: JsonResponse({"status":"ok"}), name="internal-probe"),
    path("internal/event-replay", replay_event, name="internal-event-replay"),
]

if settings.ENVIRONMENT == "local" or "engagement" in getattr(settings, "STAGING_CAPABILITIES", ()):
    from .fraud_holds import read_holds
    urlpatterns.append(path("internal/engagement/fraud-holds", read_holds))
    from .likes import update_like, read_like
    from .follows import follow_api, followed_creators
    from .analytics import video_engagement, creator_engagement
    from .discovery import discovery
    from .shares import record_share

    urlpatterns.append(path("internal/likes", update_like, name="internal-like"))
    urlpatterns.append(path("internal/likes/status", read_like, name="internal-like-status"))
    urlpatterns.append(path("internal/follows", follow_api, name="internal-follow"))
    urlpatterns.append(path("internal/follows/membership", followed_creators, name="internal-followed-creators"))
    urlpatterns.append(path("internal/engagement/analytics/video", video_engagement, name="internal-video-analytics"))
    urlpatterns.append(path("internal/engagement/analytics/creator", creator_engagement, name="internal-creator-analytics"))
    urlpatterns.append(path("internal/engagement/shares", record_share, name="internal-share"))
    for operation in ("like-counts", "play-counts", "follower-count", "trending"):
        urlpatterns.append(path("internal/engagement/" + operation, discovery, {"operation": operation}))

if settings.ENVIRONMENT == "local" or "comments" in getattr(settings, "STAGING_CAPABILITIES", ()):
    from .comments import comments_api, moderation_comment

    urlpatterns.append(path("internal/engagement/comments", comments_api, name="internal-comments"))
    urlpatterns.append(path("internal/moderation/comments/<uuid:comment_id>", moderation_comment,
                            name="internal-moderation-comment"))

# FP-NT: Identity resolves the recipients of Engagement's own domain facts (staging capability `notifications`).
if settings.ENVIRONMENT == "local" or "notifications" in getattr(settings, "STAGING_CAPABILITIES", ()):
    from .notification_context import notification_context

    urlpatterns.append(path("internal/engagement/notification-context/<uuid:resource_id>", notification_context,
                            name="internal-notification-context"))

if settings.LOCAL_POINTS_ENABLED:
    from .watch import watch_api

    urlpatterns.append(path("internal/engagement/watch/<slug:operation>", watch_api))
    # DEC-P2-27 O11 (audit BE-11): Finance reads a finalized qualified-views snapshot's rows (local points only).
    from .views_snapshots import snapshot_rows

    urlpatterns.append(path("internal/engagement/views-snapshots/<uuid:snapshot_id>", snapshot_rows,
                            name="internal-views-snapshot"))

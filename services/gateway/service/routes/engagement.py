"""Viewer engagement routes: likes, follows, shares (with their app-link files), and the following feed."""
from django.urls import path

from ..capabilities import enabled


def patterns():
    return _engagement() + _comments()


def _comments():
    """FP-CM: comments, creator comment controls, the account's block list and the administrator configuration."""
    if not enabled("comments"):
        return []
    from .. import comments as c
    from ..moderation import comment_context

    me = "api/v1/creators/me/videos/<uuid:video_id>/"
    return [
        path("api/v1/videos/<uuid:video_id>/comments", c.video_comments, name="api-video-comments"),
        path("api/v1/comments/<uuid:comment_id>/replies", c.replies, name="api-comment-replies"),
        path("api/v1/comments/<uuid:comment_id>", c.comment, name="api-comment"),
        path("api/v1/comments/<uuid:comment_id>/reports", c.report, name="api-comment-report"),
        path("api/v1/comments/<uuid:comment_id>/appeals", c.appeal, name="api-comment-appeal"),
        path(me + "comment-settings", c.video_settings, name="api-video-comment-settings"),
        path(me + "held-comments", c.held_comments, name="api-held-comments"),
        path(me + "held-comments/<uuid:comment_id>/release", c.release, name="api-held-comment-release"),
        path(me + "comments/<uuid:comment_id>", c.creator_remove, name="api-creator-comment-remove"),
        path(me + "pinned-comment", c.pinned, name="api-pinned-comment"),
        path("api/v1/creators/me/comment-settings", c.defaults, name="api-comment-defaults"),
        path("api/v1/me/blocks", c.blocks, name="api-blocks"),
        path("api/v1/me/blocks/<uuid:account_id>", c.unblock, name="api-unblock"),
        path("api/v1/admin/comments/configuration", c.configuration, name="api-comment-configuration"),
        path("api/v1/moderation/reports/<uuid:report_id>/comment-context", comment_context,
             name="api-comment-moderation-context"),
    ]


def _engagement():
    if not enabled("engagement"):
        return []
    from ..following import following_videos
    from ..follows import creator_follow
    from ..likes import video_like
    from ..shares import video_share
    from ..app_links import android_asset_links, apple_app_site_association, open_video

    return [
        path("api/v1/videos/<uuid:video_id>/like", video_like, name="api-video-like"),
        path("api/v1/videos/<uuid:video_id>/shares", video_share, name="api-video-share"),
        path("api/v1/creators/<uuid:creator_id>/follow", creator_follow, name="api-creator-follow"),
        path("api/v1/videos/following", following_videos, name="api-following-videos"),
        # Owner decision SIM-02: share links open the app; these serve only association files and a store redirect.
        path(".well-known/apple-app-site-association", apple_app_site_association, name="app-link-apple"),
        path(".well-known/assetlinks.json", android_asset_links, name="app-link-android"),
        path("open/videos/<uuid:video_id>", open_video, name="app-link-video"),
    ]

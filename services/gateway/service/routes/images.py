"""The person's own images and profile photo (P2-E17; D-10). Content and Identity keep their own purpose flags and
authority checks closed until approved, so these routes answer 503 for every purpose that is not open there."""
from django.urls import path

from ..capabilities import enabled


def patterns():
    from .. import own_images

    routes = []
    if enabled("images"):
        routes += [
            path("api/v1/me/image-assets", own_images.image_assets, name="own-image-assets"),
            path("api/v1/me/image-assets/<uuid:asset_id>", own_images.image_asset, name="own-image-asset"),
            path("api/v1/me/image-assets/<uuid:asset_id>/complete", own_images.image_asset_complete,
                 name="own-image-asset-complete"),
        ]
    if enabled("profile_photos"):
        routes += [
            path("api/v1/me/profile-photo", own_images.profile_photo, name="own-profile-photo"),
            path("api/v1/profile-photos/<uuid:photo_id>", own_images.profile_photo_link, name="profile-photo-link"),
        ]
    return routes

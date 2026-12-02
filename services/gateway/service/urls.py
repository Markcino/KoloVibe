"""Gateway URL table composed from per-domain route modules behind capability gates."""
from .routes import advertising, business, catalog, creator_studio, engagement, events, identity, moderation, points

urlpatterns = [
    *catalog.patterns(),
    *identity.patterns(),
    *creator_studio.patterns(),
    *engagement.patterns(),
    *moderation.patterns(),
    *points.patterns(),
    *business.patterns(),
    *events.patterns(),
    *advertising.patterns(),
]

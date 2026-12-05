from django.http import JsonResponse
from django.urls import path

from .health import liveness
from .api import dispatch
from .event_replay_evidence import evidence
from .orders import pricing_snapshot

urlpatterns = [
    path("health/live", liveness, name="liveness"),
    path("internal/probe", lambda request: JsonResponse({"status": "ok"}), name="internal-probe"),
    path("internal/events/event-replay/evidence", evidence, name="internal-event-replay-evidence"),
    path("internal/events/<slug:operation>", dispatch, name="internal-events"),
    path("internal/events/order-pricing/<uuid:order_id>", pricing_snapshot, name="order-pricing"),
]

from django.http import JsonResponse
from django.urls import path

from . import payments
from . import producer_replay
from . import refunds
from . import staff_api
from .health import liveness

# Finance's business routes are the signed payment-intent and refund-request endpoints for Events (service_auth.py). The sandbox
# simulator and the ledger verifier are management commands. The internal probe proves the service identity wiring.
# Issues 314 and 317: the Gateway-only Finance staff operations (grants and period close), service/staff_api.py.
urlpatterns = [
    path("health/live", liveness, name="liveness"),
    path("internal/probe", lambda request: JsonResponse({"status": "ok"}), name="internal-probe"),
    path("internal/finance/payment-intents", payments.create_intent, name="payment-intents"),
    path("internal/finance/refund-requests", refunds.create_request, name="refund-requests"),
    path("internal/event-replay", producer_replay.replay, name="internal-event-replay"),
    *(path(f"internal/finance/{name}", staff_api.dispatch, {"operation": name}, name=f"staff-{name}")
      for name in staff_api.OPERATIONS),
]

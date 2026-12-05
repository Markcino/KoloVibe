from django.http import JsonResponse
from django.urls import path

from . import payments
from . import producer_replay
from .health import liveness

# Finance's only business route is the signed payment-intent endpoint for Events (service_auth.py). The sandbox
# simulator and the ledger verifier are management commands. The internal probe proves the service identity wiring.
urlpatterns = [
    path("health/live", liveness, name="liveness"),
    path("internal/probe", lambda request: JsonResponse({"status": "ok"}), name="internal-probe"),
    path("internal/finance/payment-intents", payments.create_intent, name="payment-intents"),
    path("internal/event-replay", producer_replay.replay, name="internal-event-replay"),
]

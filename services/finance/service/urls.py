from django.conf import settings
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

# FP-NT (audit BE-24): Identity resolves the recipients of Finance's own committed payment and refund facts. Local
# development only, or where the staging `notifications` capability is open.
if settings.ENVIRONMENT == "local" or "notifications" in getattr(settings, "STAGING_CAPABILITIES", ()):
    from .notification_context import notification_context

    urlpatterns.append(path("internal/finance/notification-context/<uuid:resource_id>", notification_context,
                            name="internal-notification-context"))

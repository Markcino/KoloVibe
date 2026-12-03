from django.http import JsonResponse
from django.urls import path

from . import inbox
from .health import liveness

# The ledger's only HTTP surface is the signed business-event inbox (allowlisted producers only, service_auth.py);
# the verifier is a management command. The internal probe proves the service identity wiring.
urlpatterns = [
    path("health/live", liveness, name="liveness"),
    path("internal/probe", lambda request: JsonResponse({"status": "ok"}), name="internal-probe"),
    path("internal/finance/business-events", inbox.receive, name="business-events"),
]

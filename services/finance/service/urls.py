from django.http import JsonResponse
from django.urls import path

from .health import liveness

# The ledger has no HTTP surface yet: postings come only from Finance's own code (later the signed business-event
# inbox) and the verifier is a management command. The internal probe proves the service identity wiring.
urlpatterns = [
    path("health/live", liveness, name="liveness"),
    path("internal/probe", lambda request: JsonResponse({"status": "ok"}), name="internal-probe"),
]

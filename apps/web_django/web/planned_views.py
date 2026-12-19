"""Console pages for work whose owning service has no staff read route yet (C2 consoles, #317).

One view serves every page in `planned_operations.PAGES`. It is privileged (MFA session, re-checked with Identity on
every request), GET only, accepts no query parameters, and refuses a role the page does not allow before anything
else happens. It makes no Gateway call beyond the session check: it only says what is not available and which planned
contract operation and grant it is waiting for. When an operation is built, the page is rewritten to call it.
"""

from django.views.decorators.http import require_GET

from . import views
from .planned_operations import PAGES


@views.privileged
@require_GET
def planned(request, page):
    entry = PAGES[page]
    if request.admin_account["roles"][0] not in entry["roles"]:
        return views.error_page(request, status=403)
    if request.GET:
        return views.error_page(request, status=400)
    return views._render(request, "planned.html", {
        "title": entry["title"], "eyebrow": entry["eyebrow"], "summary": entry["summary"],
        "links": entry["links"], "gaps": entry["gaps"],
        "operations": [{"method": method, "path": path, "operation_id": operation_id, "grants": grants,
                        "built": marker != "planned"}
                       for method, path, operation_id, grants, marker in entry["operations"]]})

"""Notification administration in the privileged console (audit WC-07; FP-NT NT-R-014), administrators only.

* `GET /admin/notifications/metrics` (p2_get_admin_notifications_metrics): delivery counts for the current window and
  the oldest pending notification, shape-checked against P2NotificationMetrics.
* `PUT /admin/notifications/templates/{key}` and `PUT /admin/notifications/channels/{key}` (P2NotificationControl):
  switch one template or delivery channel on or off, naming the version the person saw and a reason code. Changing
  a template, or turning a channel on, needs Identity step-up (`identity.notification_template` and
  `identity.notification_channel`, which name no resource and are consumed by Identity itself). Turning a channel off
  is the emergency stop and needs no proof, as Identity rules; it still passes the confirmation step.

Identity has no read of the controls, so the form asks for the key and the version the person saw; Identity answers
404 for an unknown key and 409 version_conflict for a stale version. Security notices cannot be disabled (409
mandatory_template). Every write carries an Idempotency-Key from a signed intent.
"""

from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.debug import sensitive_post_parameters

from . import staff_actions as sa
from . import views

NOTICE = "notification_notice"
KINDS = {"template": ("/admin/notifications/templates/{}", "identity.notification_template", "template"),
         "channel": ("/admin/notifications/channels/{}", "identity.notification_channel", "channel")}
METRIC_FIELDS = {"window_start", "window_end", "queued", "delivered", "failed", "suppressed", "oldest_pending_at"}
CONTROL_FIELDS = {"key", "enabled", "version", "changed_at"}
UNAVAILABLE = ("Notification administration is unavailable", "Identity did not answer, or notifications are not "
               "switched on in this environment. Try again later.")
NOT_YOURS = ("This is not available to you", "Only an administrator signed in with MFA can manage notifications, "
             "and the key must be a template or channel Identity knows.")


def valid_metrics(item):
    try:
        return (sa.shaped(item, METRIC_FIELDS, METRIC_FIELDS) and sa.stamp(item["window_start"])
                and sa.stamp(item["window_end"])
                and all(sa.count(item[k]) for k in ("queued", "delivered", "failed", "suppressed"))
                and sa.optional(item["oldest_pending_at"], sa.stamp))
    except (KeyError, TypeError):
        return False


def valid_control(item):
    try:
        return (sa.shaped(item, CONTROL_FIELDS, CONTROL_FIELDS) and sa.code(item["key"])
                and type(item["enabled"]) is bool and sa.version(item["version"]) and sa.stamp(item["changed_at"]))
    except (KeyError, TypeError):
        return False


def _page(request, *, error=None, status=200):
    code, metrics = views._api("/admin/notifications/metrics", token=request.gateway_token)
    if code == 401:
        return views._expired(request)
    return views._render(request, "notifications_admin.html", {
        "title": "Notifications", "metrics": metrics if code == 200 and valid_metrics(metrics) else None,
        "intent": sa.sign(request, "notification-control", "notifications"), "error": error,
        "notice": request.session.pop(NOTICE, None), "reason_help": sa.REASON_HELP}, status=status)


@views.privileged
@sensitive_post_parameters("current_password")
def notifications(request):
    refusal = sa.guard(request, sa.ADMINISTRATOR, ("GET", "HEAD", "POST"))
    if refusal is not None:
        return refusal
    if request.GET:
        return views.error_page(request, status=400)
    if request.method != "POST":
        return _page(request)
    if "confirmation" in request.POST:
        opened = sa.confirmed(request, "notification-control", "notifications")
        if opened is None:
            return views.error_page(request, status=400)
        key, command, extra = opened
        kind, control = extra.get("kind"), extra.get("control")
        needs = kind == "template" or command.get("enabled") is True
        if (kind not in KINDS or not sa.code(control) or set(command) != {"enabled", "version", "reason_code"}
                or not sa.strict(request, {"confirmation", "current_password"} if needs else {"confirmation"})):
            return views.error_page(request, status=400)
        return _send(request, kind, control, key, command, needs)
    opened = sa.open_intent(request, "notification-control", "notifications")
    if opened is None or not sa.strict(request, {"intent", "kind", "key", "enabled", "version", "reason_code"}):
        return views.error_page(request, status=400)
    kind, control = request.POST["kind"], sa.form_code(request, "key")
    enabled, number, reason = request.POST["enabled"], sa.form_version(request), sa.form_code(request, "reason_code")
    if kind not in KINDS or control is None or enabled not in ("0", "1") or number is None or reason is None:
        return _page(request, status=400, error=(
            "Choose a template or a channel, enter its key (lower-case letters, digits and underscores), choose on "
            "or off, and enter the version you saw (a whole number) and a reason code."))
    command = {"enabled": enabled == "1", "version": number, "reason_code": reason}
    needs = kind == "template" or command["enabled"]
    rows = [("Kind", kind, "label"), ("Key", control, "code"), ("Turn", "On" if command["enabled"] else "Off", "text"),
            ("Version you saw", number, "text"), ("Reason code", reason, "code")]
    return sa.confirm(request, op="notification-control", target="notifications", command=command,
                      title=f"Confirm: change a notification {kind}", eyebrow="Notifications · controls",
                      summary=("This changes what every member receives." if needs else
                               "Turning a channel off is the emergency stop and needs no password."),
                      rows=rows, needs_password=needs, back=reverse("notifications"), hidden=(),
                      extra={"kind": kind, "control": control})


def _send(request, kind, control, key, command, needs):
    path, purpose, _ = KINDS[kind]
    token = None
    if needs:
        secret = sa.password(request)
        if secret is None:
            return views.error_page(request, status=400)
        token, refusal = sa.step_up(request, secret, purpose, None, None)
        if refusal is not None:
            return refusal
    status, result = views._api(path.format(control), method="PUT", token=request.gateway_token, data=command,
                                idempotency_key=key, step_up_token=token)
    if status != 200:
        return sa.refused(request, status, result, not_yours=NOT_YOURS, unavailable=UNAVAILABLE)
    if (not valid_control(result) or result["key"] != control or result["enabled"] != command["enabled"]
            or result["version"] != command["version"] + 1):
        return sa.message(request, "The change could not be verified", "Identity's answer did not match your "
                          "request. Check the setting before trying again.", 503)
    request.session[NOTICE] = (f"Saved. The {kind} {control} is now {'on' if result['enabled'] else 'off'} "
                               f"(version {result['version']}).")
    return redirect(reverse("notifications"))

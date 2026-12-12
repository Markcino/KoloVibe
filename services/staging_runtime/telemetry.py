"""Redacted structured logs with request correlation for every staging service (#145, FND-15, ADR-017).

Platform neutral on purpose. The monitoring platform, notification channel, retention and on-call path are owner
decisions (OD-08) that are not yet made, so this module only makes each container write one JSON object per line on
stdout, which any collector can ingest. It sends nothing anywhere itself.

* Correlation: every request gets an `X-Request-ID`. The Gateway is the edge, so it always mints its own and never
  trusts one from the internet. An internal service keeps a well-formed id from its caller (the Gateway's signed
  request), and mints one otherwise. The id goes back on the response and on every log line of that request.
* Access line: one `kolovibe.access` line per request with the method, the route shape (identifiers replaced by
  `{id}`), the status and the duration. Never a query string, a body, a header value or a client address.
* Redaction: every message passes through `redact()`, which removes bearer tokens, credential-looking `key=value`
  pairs, e-mail addresses and long opaque tokens, and caps the length. An exception is recorded by its type only:
  exception messages can carry user data.

The metrics the alerts need (5xx rate, authentication refusals, latency) are derived from the access lines by the
platform once chosen; queue, audit and media backlogs already come from `signals.py`.
"""
import contextvars
import json
import logging
import re
import secrets
import time

REQUEST_ID = contextvars.ContextVar("kolovibe_request_id", default=None)
HEADER = "X-Request-ID"
VALID_ID = re.compile(r"[A-Za-z0-9-]{16,64}")
MAX_MESSAGE = 2000
UUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")
NUMBER = re.compile(r"(?<=/)\d+(?=/|$)")
REDACTIONS = (
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer [redacted]"),
    (re.compile(r"(?i)\b(password|passwd|secret|token|api[_-]?key|authorization|cookie|signature)"
                r"(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&]+)"), r"\1\2[redacted]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[email]"),
    (re.compile(r"\b[A-Za-z0-9_-]{32,}\b"), "[token]"),
)


def redact(text):
    text = str(text)
    for pattern, replacement in REDACTIONS:
        text = pattern.sub(replacement, text)
    return text if len(text) <= MAX_MESSAGE else text[:MAX_MESSAGE] + "...[truncated]"


def route_shape(path):
    """The path with identifiers replaced, so a log line names the route and never the object."""
    return NUMBER.sub("{id}", UUID.sub("{id}", path))[:200]


def new_id():
    return secrets.token_hex(16)


class JsonFormatter(logging.Formatter):
    """One JSON object per record: time, level, service, logger, request id and a redacted message."""

    def __init__(self, service):
        super().__init__()
        self.service = service

    def format(self, record):
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + "Z",
            "level": record.levelname,
            "service": self.service,
            "logger": record.name,
            "request_id": REQUEST_ID.get(),
        }
        fields = getattr(record, "kolovibe", None)
        if isinstance(fields, dict):
            entry.update({key: value for key, value in fields.items() if key in ACCESS_FIELDS})
        else:
            entry["message"] = redact(record.getMessage())
        if record.exc_info and record.exc_info[0] is not None:
            entry["exception"] = record.exc_info[0].__name__
        return json.dumps(entry, separators=(",", ":"), sort_keys=True)


ACCESS_FIELDS = ("event", "method", "route", "status", "duration_ms")


def logging_config(service):
    """The Django LOGGING value for a staging service: everything to stdout through the redacting formatter."""
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"json": {"()": JsonFormatter, "service": service}},
        "handlers": {"stdout": {"class": "logging.StreamHandler", "stream": "ext://sys.stdout",
                                "formatter": "json"}},
        "root": {"handlers": ["stdout"], "level": "INFO"},
        # Django's request logger repeats the access line with the full path and the exception text: drop it.
        "loggers": {"django.request": {"handlers": [], "level": "ERROR", "propagate": False},
                    "django.server": {"handlers": [], "propagate": False}},
    }


access_logger = logging.getLogger("kolovibe.access")


class RequestTelemetryMiddleware:
    """Outermost staging middleware: correlation id in and out, and one access line per request."""

    def __init__(self, get_response, service=None):
        from django.conf import settings

        self.get_response = get_response
        self.edge = (service or settings.KOLOVIBE_SERVICE_NAME) == "gateway"

    def __call__(self, request):
        supplied = request.headers.get(HEADER, "")
        request_id = supplied if not self.edge and VALID_ID.fullmatch(supplied) else new_id()
        token = REQUEST_ID.set(request_id)
        started = time.monotonic()
        status = 500
        try:
            response = self.get_response(request)
            status = response.status_code
            response[HEADER] = request_id
            return response
        finally:
            access_logger.info("request", extra={"kolovibe": {
                "event": "request", "method": request.method[:10], "route": route_shape(request.path),
                "status": status, "duration_ms": int((time.monotonic() - started) * 1000)}})
            REQUEST_ID.reset(token)


def outbound_headers():
    """The correlation header for a call to another service made while handling a request, or none."""
    request_id = REQUEST_ID.get()
    return {HEADER: request_id} if request_id else {}

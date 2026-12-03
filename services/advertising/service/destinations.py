"""Creative destinations (DR-AD-27; AD-R-024, AD-R-025; AC-AD-022).

A destination is typed. `business_listing` and `event` name an in-app object by id; Advertising cannot yet confirm the
object exists or belongs to the advertiser (no approved Business or Events check, DR-AD-11), so the reviewer checks
it. `external_https` is fully validated here, but a creative cannot store one while flags.EXTERNAL_DESTINATIONS is
closed. The server never follows the address and never takes a click destination from a client.

What this cannot prove without network access: where a host resolves, or whether it redirects. Both stay reviewer
checks, and the hosts the owner lists as shorteners or redirectors are refused outright.
"""
import ipaddress
import unicodedata
from urllib.parse import unquote, urlsplit

from . import flags, policy
from .errors import ApiError, invalid
from .validation import uuid_text

KINDS = ("business_listing", "event", "external_https")
MAX_LENGTH = 2048  # DOC-205 P2Creative.destination.ref maxLength
# Names that only ever reach the device or a private network.
LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home", ".arpa", ".test", ".example", ".invalid")


def _refuse():
    return ApiError(400, "The destination is not accepted", "unsafe_destination")


def external_https(ref):
    """Return (normalised URL, host) for a safe outward https address, else 400 unsafe_destination."""
    if not isinstance(ref, str) or not 1 <= len(ref) <= MAX_LENGTH or not ref.isascii():
        raise _refuse()
    if any(ord(char) <= 32 or ord(char) == 127 or char in '\\<>"{}|^`' for char in ref):
        raise _refuse()
    try:
        parts = urlsplit(ref)
        port = parts.port
    except ValueError:
        raise _refuse() from None
    if parts.scheme != "https" or not parts.netloc or port is not None or "@" in parts.netloc:
        raise _refuse()
    host = parts.netloc.lower()
    if host.startswith("[") or host != (parts.hostname or "") or host.endswith("."):
        raise _refuse()
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise _refuse()
    if not policy.HOST.fullmatch(host) or any(label.startswith("xn--") for label in host.split(".")):
        raise _refuse()  # IP-like, malformed or punycode (look-alike) hosts
    if host == "localhost" or host.endswith(LOCAL_SUFFIXES):
        raise _refuse()
    blocked = policy.blocked_destination_hosts()
    if any(host == name or host.endswith("." + name) for name in blocked):
        raise _refuse()
    # An address that carries another address is a redirector, whatever the host.
    carried = unquote(unquote(parts.path + "?" + parts.query + "#" + parts.fragment)).lower()
    if "://" in carried or "//" in carried.split("?", 1)[1] or unicodedata.normalize("NFKC", carried) != carried:
        raise _refuse()
    return parts._replace(netloc=host).geturl(), host


def destination(value):
    """DOC-205 P2Creative.destination -> (kind, ref, host). Outward addresses are refused while their flag is closed."""
    if not isinstance(value, dict) or set(value) != {"kind", "ref"} or value["kind"] not in KINDS:
        raise invalid()
    kind, ref = value["kind"], value["ref"]
    if kind == "external_https":
        if not flags.EXTERNAL_DESTINATIONS:
            raise ApiError(409, "Outward destinations are not enabled", "external_destination_disabled")
        url, host = external_https(ref)
        return kind, url, host
    return kind, str(uuid_text(ref)), ""

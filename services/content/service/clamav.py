"""ClamAV for the image worker (DEC-P2-27 O7): the clamd INSTREAM protocol over a local Unix socket.

The scanner runs beside the sandboxed media worker and is reached only through a socket file shared with it
(`KOLOVIBE_CLAMD_SOCKET`), never over the network. It is in addition to the structural screen and the re-encode,
not instead of them. Anything other than a clean answer fails closed: a match rejects the image, and a missing
socket, a timeout, a size-limit refusal or a reply this module does not understand makes the scanner unavailable,
so the image is rejected rather than passed unscanned.
"""
import socket
import struct

from django.conf import settings

CHUNK = 65536
MAX_REPLY = 1024
CLEAN = b"stream: OK"


class Unavailable(Exception):
    """The scanner could not give a verdict."""


class Infected(Exception):
    """The scanner matched a signature. The signature name is not kept: it is not needed and may echo content."""


def _socket_path():
    path = getattr(settings, "CONTENT_CLAMD_SOCKET", "")
    if not isinstance(path, str) or not path.startswith("/"):
        raise Unavailable
    return path


def scan_bytes(data, *, timeout=None):
    """Return None for a clean verdict; raise Infected or Unavailable otherwise."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise Unavailable
    timeout = timeout if timeout is not None else getattr(settings, "CONTENT_CLAMD_TIMEOUT_SECONDS", 30)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
            conn.settimeout(timeout)
            conn.connect(_socket_path())
            conn.sendall(b"zINSTREAM\0")
            view = memoryview(data)
            for start in range(0, len(view), CHUNK):
                piece = view[start:start + CHUNK]
                conn.sendall(struct.pack(">I", len(piece)) + piece)
            conn.sendall(struct.pack(">I", 0))
            reply = b""
            while not reply.endswith(b"\0"):
                part = conn.recv(256)
                if not part:
                    break
                reply += part
                if len(reply) > MAX_REPLY:
                    raise Unavailable
    except OSError:
        raise Unavailable from None
    answer = reply.rstrip(b"\0").strip()
    if answer == CLEAN:
        return None
    if answer.startswith(b"stream: ") and answer.endswith(b" FOUND"):
        raise Infected
    raise Unavailable  # "... ERROR", a size-limit refusal, or anything unexpected

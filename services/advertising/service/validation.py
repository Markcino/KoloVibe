"""Allowlist field validation: unknown fields, wrong types, control characters and out-of-bounds values are 400."""
import re
import unicodedata
from datetime import datetime
from uuid import UUID

from .errors import invalid

CODE = re.compile(r"[a-z][a-z0-9_]{0,79}")  # DOC-205 reason_code: ^[a-z][a-z0-9_]*$, at most 80


def clean_text(value, minimum, maximum, *, multiline=False):
    if not isinstance(value, str):
        raise invalid()
    value = unicodedata.normalize("NFC", value).strip()
    if not minimum <= len(value) <= maximum:
        raise invalid()
    for char in value:
        code = ord(char)
        if 0xD800 <= code <= 0xDFFF or (code < 32 and not (multiline and char in "\n\r\t")) or code == 127:
            raise invalid()
    return value


def uuid_text(value):
    try:
        parsed = UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise invalid() from None
    if str(parsed) != value:
        raise invalid()
    return parsed


def code_text(value):
    if not isinstance(value, str) or not CODE.fullmatch(value):
        raise invalid()
    return value


def version(value):
    if type(value) is not int or not 1 <= value <= 2_147_483_647:
        raise invalid()
    return value


def choice(*allowed):
    def check(value):
        if value not in allowed:
            raise invalid()
        return value
    return check


def instant(value):
    """An RFC 3339 date-time with an explicit offset; naive times are refused."""
    if not isinstance(value, str) or len(value) > 40:
        raise invalid()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise invalid() from None
    if parsed.tzinfo is None:
        raise invalid()
    return parsed


def parse(data, fields):
    """`fields` maps name -> (validator, required). Returns validated values; extra or missing fields raise 400."""
    if not isinstance(data, dict) or set(data) - set(fields):
        raise invalid()
    if any(required and name not in data for name, (_, required) in fields.items()):
        raise invalid()
    return {name: fields[name][0](value) for name, value in data.items()}


def page_params(data, page_size):
    """Opaque UUID cursor and a bounded page size."""
    cursor = data.get("cursor")
    limit = data.get("limit", page_size)
    if cursor is not None:
        cursor = uuid_text(cursor)
    if isinstance(limit, str):
        if not limit.isdigit() or len(limit) > 3:
            raise invalid()
        limit = int(limit)
    if type(limit) is not int or not 1 <= limit <= page_size:
        raise invalid()
    return cursor, limit


# The cursor/limit pair every paged operation accepts, for `parse(data, {**PAGE, ...})`.
PAGE = {"cursor": (lambda v: v, False), "limit": (lambda v: v, False)}

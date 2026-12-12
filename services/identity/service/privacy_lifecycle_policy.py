"""Fail-closed runtime policy for reversible privacy lifecycle operations.

This module deliberately does not execute erasure, purge, backup expiry, or email delivery. Callers must request
the specific capability they need. The runtime policy has no built-in recovery or retention values: a missing,
unreadable, or invalid file yields a fully closed policy.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import logging
import os
from pathlib import Path
import re

logger = logging.getLogger(__name__)

POLICY_ENV = "KOLOVIBE_PRIVACY_LIFECYCLE_POLICY_FILE"
FIELDS = frozenset({
    "policy_id",
    "lifecycle_enabled",
    "recovery_window_days",
    "permanent_erasure_enabled",
    "scheduled_purge_enabled",
    "backup_expiry_enabled",
    "production_enforcement",
    "completion_notice_delivery_enabled",
})
_POLICY_ID = re.compile(r"[A-Za-z0-9._-]{1,64}\Z")
_LOCAL_ENVIRONMENTS = frozenset({"local", "test"})


class InvalidPolicy(ValueError):
    """The configured policy is malformed or internally inconsistent."""


class PolicyRefused(RuntimeError):
    """The requested lifecycle operation is not explicitly enabled by policy."""


class InvalidRecoveryTime(ValueError):
    """A request or attempt timestamp cannot be used to evaluate a recovery window."""


@dataclass(frozen=True)
class Policy:
    policy_id: str = ""
    lifecycle_enabled: bool = False
    recovery_window_days: int | None = None
    permanent_erasure_enabled: bool = False
    scheduled_purge_enabled: bool = False
    backup_expiry_enabled: bool = False
    production_enforcement: bool = False
    completion_notice_delivery_enabled: bool = False


CLOSED = Policy()


def validate(policy):
    """Validate parsed or in-memory policy objects using the same fail-closed rules."""
    if type(policy) is not Policy:
        raise InvalidPolicy("policy must be a Policy instance")

    if not isinstance(policy.policy_id, str):
        raise InvalidPolicy("policy_id is invalid")
    if policy.policy_id and not _POLICY_ID.fullmatch(policy.policy_id):
        raise InvalidPolicy("policy_id is invalid")
    if policy.lifecycle_enabled and not _POLICY_ID.fullmatch(policy.policy_id):
        raise InvalidPolicy("enabled lifecycle requires a policy_id")

    for field in (
        "lifecycle_enabled",
        "permanent_erasure_enabled",
        "scheduled_purge_enabled",
        "backup_expiry_enabled",
        "production_enforcement",
        "completion_notice_delivery_enabled",
    ):
        if type(getattr(policy, field)) is not bool:
            raise InvalidPolicy(f"{field} must be a boolean")

    days = policy.recovery_window_days
    if days is None:
        if policy != CLOSED:
            raise InvalidPolicy("recovery_window_days must be explicitly configured")
    elif type(days) is not int or days <= 0:
        raise InvalidPolicy("recovery_window_days must be a positive integer")
    elif not policy.policy_id:
        raise InvalidPolicy("configured recovery window requires a policy_id")

    # These are intentionally non-enableable in this implementation. A caller-supplied JSON boolean or constructed
    # Policy object is not evidence of legal/owner approval.
    closed_controls = (
        "permanent_erasure_enabled",
        "scheduled_purge_enabled",
        "backup_expiry_enabled",
        "production_enforcement",
    )
    if any(getattr(policy, field) for field in closed_controls):
        raise InvalidPolicy("destructive and production controls are not enableable here")
    if policy.completion_notice_delivery_enabled and not policy.lifecycle_enabled:
        raise InvalidPolicy("completion-notice delivery requires the enabled lifecycle")
    return policy


def parse(text):
    """Parse a complete runtime policy; no fields or values are silently defaulted."""
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        raise InvalidPolicy("not valid JSON") from None
    if not isinstance(value, dict) or set(value) != FIELDS:
        raise InvalidPolicy("policy fields do not match the required schema")
    if type(value["recovery_window_days"]) is not int or value["recovery_window_days"] <= 0:
        raise InvalidPolicy("recovery_window_days must be an explicitly configured positive integer")
    return validate(Policy(**value))


def current():
    """Read the configured policy; missing or invalid configuration is closed and logged."""
    path = os.environ.get(POLICY_ENV, "")
    if not path:
        logger.error("Privacy lifecycle policy is not configured; lifecycle operations remain closed")
        return CLOSED
    try:
        return parse(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, InvalidPolicy) as error:
        reason = error.args[0] if isinstance(error, InvalidPolicy) else type(error).__name__
        logger.error("Privacy lifecycle policy refused (%s); lifecycle operations remain closed", reason)
        return CLOSED


def recovery_deadline(created_at: datetime, policy: Policy | None = None) -> datetime:
    """Return the configured request recovery deadline; this does not schedule deletion or purge."""
    policy = require_lifecycle(policy)
    if not _timezone_aware(created_at):
        raise InvalidRecoveryTime("request creation time must be timezone-aware")
    if policy.recovery_window_days is None:
        raise PolicyRefused("recovery window is not configured")
    try:
        return created_at + timedelta(days=policy.recovery_window_days)
    except OverflowError:
        raise PolicyRefused("configured recovery window is outside the supported datetime range") from None


def _timezone_aware(value):
    if not isinstance(value, datetime) or value.tzinfo is None:
        return False
    try:
        return value.utcoffset() is not None
    except (OverflowError, TypeError, ValueError):
        return False


def require_lifecycle(policy: Policy | None = None) -> Policy:
    policy = validate(current() if policy is None else policy)
    if not policy.lifecycle_enabled:
        raise PolicyRefused("reversible privacy lifecycle is not enabled")
    environment = os.environ.get("KOLOVIBE_ENV", "")
    if environment not in _LOCAL_ENVIRONMENTS:
        raise PolicyRefused("reversible privacy lifecycle is restricted to local/test environments")
    return policy


def require_recovery(created_at: datetime, now: datetime, policy: Policy | None = None) -> datetime:
    """Refuse an expired recovery attempt. Callers remain responsible for ownership authentication and auditing."""
    policy = require_lifecycle(policy)
    if not _timezone_aware(now):
        raise InvalidRecoveryTime("recovery attempt time must be timezone-aware")
    try:
        created_in_future = created_at > now
    except TypeError:
        raise InvalidRecoveryTime("request and recovery times are not comparable") from None
    if created_in_future:
        raise InvalidRecoveryTime("request creation time is in the future")
    deadline = recovery_deadline(created_at, policy)
    if now >= deadline:
        raise PolicyRefused("recovery window has expired")
    return deadline


def require_permanent_erasure(policy: Policy | None = None) -> Policy:
    raise PolicyRefused("permanent erasure is not enableable in this implementation")


def require_scheduled_purge(policy: Policy | None = None) -> Policy:
    raise PolicyRefused("scheduled purge is not enableable in this implementation")


def require_backup_expiry(policy: Policy | None = None) -> Policy:
    raise PolicyRefused("backup expiry is not enableable in this implementation")


def require_completion_notice_delivery(policy: Policy | None = None, *, copy_configured: bool = False) -> Policy:
    """#310: the policy flag alone is not enough. The caller must also hold owner-approved completion copy
    (service/completion_notice.py), which names its approving decision; the flag is never evidence of approval."""
    if not copy_configured:
        raise PolicyRefused("completion delivery needs approved completion copy")
    policy = require_lifecycle(policy)
    if not policy.completion_notice_delivery_enabled:
        raise PolicyRefused("completion-notice delivery is not enabled")
    return policy

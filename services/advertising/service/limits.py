"""Abuse-control budgets: engineering security defaults, the same starting values as Business (DR-BZ-22).

These are rate limits, not product policy. Owner policy values (advertiser and team limits, invitation lifetime) are
not here: they are read from the reviewed policy file by service/policy.py and fail closed when absent.
"""
from datetime import timedelta

# (limit, window) per actor. Attempts count, successful or not.
BUDGETS = {
    "register": (5, timedelta(days=1)),
    "invite": (20, timedelta(days=1)),
    "redeem": (10, timedelta(hours=1)),
    "read": (600, timedelta(hours=1)),
    "edit": (60, timedelta(hours=1)),
    "admin": (300, timedelta(hours=1)),
    "verification": (10, timedelta(days=1)),
    "review": (600, timedelta(hours=1)),
}
PAGE_SIZE = 50
MAX_EVIDENCE_ITEMS = 20  # DOC-205 P2Verification.evidence maxItems

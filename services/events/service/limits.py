"""Abuse-control budgets: engineering security defaults, the same starting values as Business (DR-BZ-22).

These are rate limits, not product policy. Owner policy values (organizer and team limits, invitation lifetime) are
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
    "public_read": (1200, timedelta(hours=1)),
    "checkin": (600, timedelta(hours=1)),  # scans per scanner account: the same starting value as "read" and "review"
    "reserve": (30, timedelta(hours=1)),  # holds and releases per account (DR-EV-23 asks for an owner budget later)  # per signed-in account, or per client address (Business DR-BZ-22)
}
PAGE_SIZE = 50
MAX_EVIDENCE_ITEMS = 20  # DOC-205 P2Verification.evidence maxItems
# Abuse bounds on stored rows (engineering, like PAGE_SIZE), not product policy: an organizer far beyond these is
# automated, and the bound keeps one tenant from filling the table.
MAX_VENUES_PER_ORGANIZER = 200
MAX_DRAFT_EVENTS_PER_ORGANIZER = 200
MAX_TICKET_TYPES_PER_EVENT = 50

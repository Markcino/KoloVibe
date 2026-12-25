"""The one format rule for the moderation policy versions the console cites (E-16).

DOC-205 `policy_version`: `^[a-z][a-z0-9_]*$`, at most 80 characters. The console reads
`KOLOVIBE_COMMENT_POLICY_VERSION` and `KOLOVIBE_PHOTO_POLICY_VERSION` through this module, and
`scripts/validate_production_stack.py` loads this same file (it imports nothing from Django) so that a value the
console would refuse is refused before deployment too.
"""

import re

RULE = re.compile(r"[a-z][a-z0-9_]{0,79}")
UNSET, MISCONFIGURED, CONFIGURED = "unset", "misconfigured", "configured"
DESCRIPTION = "lowercase letters, digits and underscores, starting with a letter, at most 80 characters"


def state(value):
    """`unset` (empty: decisions stay off by design), `misconfigured` (set but unusable) or `configured`."""
    if value is None or value == "":
        return UNSET
    return CONFIGURED if isinstance(value, str) and RULE.fullmatch(value) else MISCONFIGURED

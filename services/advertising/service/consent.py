"""Server-side advertising consent gate (DEC-P2-27 O5; DR-AD-07, DR-AD-40 option A).

Consent is opt-in per purpose and off by default: `ads_delivery` before any sponsored item is chosen, and
`ads_measurement` before an impression or click report is accepted. A person without the purpose sees no sponsored
item, and withdrawal takes effect on the next request because the state is read for every request, never cached.

Identity is the consent authority (GD-06; DOC-205 `x-governance.consent-authority`). Its purpose-bound record
(`P2ConsentState`) is planned, not built, and its purpose enum does not yet carry the two advertising purposes. So no
reader is wired: `READER` is None and every check answers "not granted". This is the DR-AD-07 rule: until the consent
source exists, no ad decision and no measurement report is accepted for anyone. Wiring a reader is a reviewed code
change together with the Identity record; nothing in a request, an environment variable or the policy file can stand
in for it, and the client's own claim of consent is never evidence.

A reader is a callable `(account_id, purpose) -> {"granted": bool, "version": int | None}`. Any other answer, and any
error it raises, counts as not granted (fail closed).
"""

PURPOSES = ("ads_delivery", "ads_measurement")
DELIVERY, MEASUREMENT = PURPOSES

# The Identity purpose-consent reader. None until the Identity record is built and reviewed (see the module docstring).
READER = None


def granted(account_id, purpose, version=None):
    """True only when the consent authority says this account granted this purpose (at `version`, when given)."""
    if purpose not in PURPOSES:
        raise ValueError("Unknown consent purpose")
    reader = READER
    if reader is None:
        return False
    try:
        state = reader(account_id, purpose)
    except Exception:  # noqa: BLE001 - an unavailable or failing authority is "not granted", never an error leak
        return False
    if not isinstance(state, dict) or state.get("granted") is not True:
        return False
    if version is not None and state.get("version") != version:
        return False  # the person saw an older wording: ask again rather than infer consent
    return True

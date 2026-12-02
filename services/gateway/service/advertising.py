"""Advertising routes: authenticate, gate and forward through the shared domain endpoint (service/events.py).

All Advertising rules, validation and authorization live in the Advertising service. Step-up attestations are not
yet issued by Identity, so none is forwarded and the service refuses step-up operations (fail closed). Live
advertising, purchase channels and billing are not part of this surface.
"""
from .events import domain_endpoint

# operation -> (who, verified_email, allowed query parameters)
OPERATIONS = {
    "advertiser_register": ("customer", True, ()),
    "advertiser_list_mine": ("customer", False, ("cursor", "limit")),
    "advertiser_get": ("customer", False, ()),
    "advertiser_update": ("customer", False, ()),
    "member_list": ("customer", False, ("cursor", "limit")),
    "invitation_create": ("customer", False, ()),
    "invitation_revoke": ("customer", False, ()),
    "invitation_redeem": ("customer", True, ()),
    "member_update": ("customer", False, ()),
    "member_remove": ("customer", False, ()),
    "advertiser_close": ("customer", False, ()),
    "grant_list": ("administrator", False, ("cursor", "limit")),
    "grant_create": ("administrator", False, ()),
    "grant_revoke": ("administrator", False, ()),
    "verification_get": ("customer", False, ()),
    "verification_submit": ("customer", False, ()),
    "verification_respond": ("customer", False, ()),
    "review_queue": ("staff", True, ("cursor", "limit", "assignment")),
    "review_case": ("staff", True, ("assignment",)),
    "review_claim": ("staff", True, ()),
    "review_decide": ("staff", True, ()),
    "advertiser_suspend": ("staff", True, ()),
    "advertiser_restore": ("staff", True, ()),
}

advertising_endpoint = domain_endpoint("advertising", OPERATIONS)

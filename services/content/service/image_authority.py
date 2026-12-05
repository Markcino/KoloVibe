"""Owning-domain authority over an image's subject (P2-E17 design step 1; DOC-205 x-shared-image-pipeline).

Content never decides who may edit an event, a creative or a business record, and never takes an actor, owner,
approval or state from the request as authority. It asks the domain that owns the purpose whether this actor may
edit this exact subject now, and that domain answers with the subject's current revision.

No owning domain exposes that interface yet, so AUTHORITIES is empty and every purpose fails closed with
AuthorityUnavailable. Each domain's interface is a later reviewed slice: Events for `event_image`, Advertising for
`ad_creative`, Business for `business_image`. `avatar_profile` has no assigned owner (DEC-P2-26, profile-photo
decision D-3), so it stays closed whatever is registered.

An authority is a callable `(purpose, actor_id, subject_id) -> Decision`. Any exception it raises, and any answer
that is not exactly a Decision, counts as unavailable, never as permission.
"""
from dataclasses import dataclass
from uuid import UUID

from .image_policy import PURPOSE_OWNERS

AUTHORITIES = {}


class AuthorityUnavailable(Exception):
    pass


@dataclass(frozen=True)
class Decision:
    allowed: bool
    subject_revision: int | None = None


def authorize(purpose, actor_id, subject_id):
    """The owning domain's current decision for this actor and subject, or AuthorityUnavailable."""
    if purpose not in PURPOSE_OWNERS or type(actor_id) is not UUID or type(subject_id) is not UUID:
        raise AuthorityUnavailable
    owner = PURPOSE_OWNERS[purpose]
    authority = AUTHORITIES.get(owner) if owner is not None else None
    if authority is None:
        raise AuthorityUnavailable
    try:
        decision = authority(purpose, actor_id, subject_id)
    except Exception:  # an owner outage or malformed answer must close, whatever its type  # noqa: BLE001
        raise AuthorityUnavailable from None
    if type(decision) is not Decision or type(decision.allowed) is not bool:
        raise AuthorityUnavailable
    if decision.allowed and (type(decision.subject_revision) is not int or decision.subject_revision < 0):
        raise AuthorityUnavailable
    return decision

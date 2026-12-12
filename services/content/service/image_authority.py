"""Owning-domain authority over an image's subject (P2-E17 design step 1; DOC-205 x-shared-image-pipeline).

Content never decides who may edit an event, a creative or a business record, and never takes an actor, owner,
approval or state from the request as authority. It asks the domain that owns the purpose whether this actor may
edit this exact subject now, and that domain answers with the subject's current revision.

Identity answers for `avatar_profile` (DEC-P2-27 O7, D-10) through its signed internal view; a person may change only
their own photo. Every other purpose still has no registered interface and fails closed with AuthorityUnavailable:
Events for `event_image`, Advertising for `ad_creative` and Business for `business_image` are later reviewed slices.
A registered authority does not open a purpose: the `shared_images.purposes` capability flag still has to.

An authority is a callable `(purpose, actor_id, subject_id) -> Decision`. Any exception it raises, and any answer
that is not exactly a Decision, counts as unavailable, never as permission.
"""
from dataclasses import dataclass
import json
from uuid import UUID

from .image_policy import PURPOSE_OWNERS
from .internal_client import signed_internal_request

MAX_ANSWER = 256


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


def identity_avatar(purpose, actor_id, subject_id):
    """Ask Identity whether this actor may change this profile photo now. Any failure raises, which closes."""
    payload = json.dumps({"purpose": purpose, "actor_id": str(actor_id), "subject_id": str(subject_id)},
                         separators=(",", ":")).encode()
    with signed_internal_request("identity", "/internal/avatar/authority", method="POST", payload=payload) as peer:
        if peer.status != 200:
            raise ValueError("Unexpected identity response")
        raw = peer.read(MAX_ANSWER + 1)
    if len(raw) > MAX_ANSWER:
        raise ValueError("Identity response too large")
    data = json.loads(raw)
    if not isinstance(data, dict) or type(data.get("allowed")) is not bool:
        raise ValueError("Invalid identity response")
    if not data["allowed"]:
        if set(data) != {"allowed"}:
            raise ValueError("Invalid identity response")
        return Decision(False)
    if set(data) != {"allowed", "subject_revision"}:
        raise ValueError("Invalid identity response")
    return Decision(True, data["subject_revision"])


AUTHORITIES = {"identity": identity_avatar}

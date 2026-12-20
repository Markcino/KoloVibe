"""Response shapes (DOC-205 P2 schemas). Each is an explicit allowlist; nothing else leaves the service."""


def organizer_view(organizer, role):
    """P2OrganizerView. `role` is None in a staff answer: staff hold no membership (see the E1b results, gap G-1)."""
    return {"id": str(organizer.id), "state": organizer.state, "version": organizer.version,
            "display_name": organizer.display_name, "description": organizer.description,
            "membership_role": role, "verification_state": organizer.verification_state}


def member_view(membership):
    return {"id": str(membership.id), "account_id": str(membership.account_id), "role": membership.role,
            "state": membership.state, "joined_at": membership.joined_at.isoformat(),
            "display_name": membership.display_name or None}


def invitation_receipt(invitation):
    """Without the code: the dispatcher adds it to the first answer only, and it is never stored (P2OrganizerInvitationReceipt)."""
    return {"id": str(invitation.id), "expires_at": invitation.expires_at.isoformat(), "role": invitation.role}


def grant_view(grant):
    state = grant.state
    if state == "active" and grant.is_expired:
        state = "expired"
    return {"id": str(grant.id), "account_id": str(grant.account_id), "grant": grant.grant,
            "scope_id": None if grant.scope_id is None else str(grant.scope_id), "state": state,
            "requested_by": str(grant.requested_by_account_id), "approved_by": str(grant.approved_by_account_id),
            "expires_at": None if grant.expires_at is None else grant.expires_at.isoformat(),
            "version": grant.version}


def page(items, limit, view):
    return {"items": [view(item) for item in items[:limit]],
            "next_cursor": str(items[limit - 1].id) if len(items) > limit else None}


def verification_view(case):
    """P2VerificationView for the organizer's own team: no evidence, no reviewer identity."""
    return {"id": str(case.id), "organization_id": str(case.organizer_id), "state": case.state,
            "version": case.version, "submitted_at": case.submitted_at.isoformat(),
            "reason_code": case.reason_code or None}


def case_view(case, evidence=True):
    """P2VerificationCase for a reviewer entitled to the case."""
    return {"id": str(case.id), "organization_id": str(case.organizer_id), "state": case.state,
            "version": case.version,
            "claimed_by": None if case.claimed_by_account_id is None else str(case.claimed_by_account_id),
            "evidence": [{"kind": e.kind, "reference": e.reference}
                         for e in case.evidence.order_by("created_at", "id")] if evidence else [],
            "reason_code": case.reason_code or None}

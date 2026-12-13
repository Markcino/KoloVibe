"""Revenue-sharing policy versions (P5-02, #314; FIN accounting design 5.1 and 5.2; FN-R-030, FN-R-031; DEC-P2-05,
DEC-P2-17).

A version holds every parameter the allocation engine reads, and nothing has a default: not here, not in settings,
not in the database. A draft may leave a parameter null; approval refuses while any is null (`parameter_not_approved`)
and the engine re-checks the same rules on every run. The 40/60 creator/platform split is a provisional owner
direction (DEC-P2-05): it becomes usable only inside an approved version, like every other value.

What is undecided is refused, not guessed. Net revenue, reserve, tax, FX and the minimum allocation (DR-FIN-12, 14,
18; AC-04, AC-05) have no implementation in the engine, so a version may only declare each of them explicitly not
applicable with a justification code; any other value is `parameter_unsupported` until that rule is approved and built.

DEC-P2-27 O11 approved the sandbox values of the rest: half-even pool rounding, the basis (finalized qualified views per
creator, never Points), the shareable classes (network ads, direct ads, sponsorship; never ticket face value) and a
30-day hold on new allocations. They come from the reviewed policy file (`policy.creator_pool_rules`), and a version
must agree with them: the same rounding and basis, shareable classes within the approved ones, and the same hold
(`{"hold_days": n}`). A version that disagrees, or a missing file, is refused at approval and on every run.

Approval requires a submitted version, an approver who is not the author (FN-R-030), an independent accountant's
evidence reference (DR-FIN-04) and an effective date strictly in the future. It then needs the approver's Finance grant
under step-up (DR-FIN-06, DR-FIN-41). Neither exists yet, so `require_approver` refuses every approval: activation fails
closed until that slice is built. Only `sandbox_fixture` versions can exist (DR-FIN-07).

One version is in force at a time. Approving a version supersedes the approved one, which stays in force until the new
version's start (`effective_until`) and never after; a new start must be later than the replaced version's start. The
engine uses a version only when it is the one in force (`in_force`), and the database freezes every approval column.
"""
import hashlib
import re

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import money, policy
from .event_signing import canonical
from .models import REVENUE_SOURCE_CLASSES, SharingPolicyVersion

ALLOCATION_METHOD = "largest_remainder_ascending_account_id"  # DEC-P2-17 principle 6; still declared per version
NOT_APPLICABLE_ONLY = ("net_revenue_policy", "reserve_policy", "tax_policy", "fx_policy", "minimum_allocation")
PARAMETERS = ("creator_share_bps", "platform_share_bps", "shareable_classes", "pool_rounding", "allocation_method",
              "allocation_basis", "hold_policy", *NOT_APPLICABLE_ONLY)
CODE = re.compile(r"[a-z][a-z0-9_]{0,79}")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}")
EVIDENCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/#-]{0,127}")


class PolicyRefused(ValueError):
    def __init__(self, code, parameters=()):
        super().__init__(code)
        self.code, self.parameters = code, tuple(parameters)


def content_hash(parameters):
    return hashlib.sha256(canonical(parameters)).hexdigest()


def _valid(name, value):
    """Whether a non-null value is one the engine implements."""
    if name in ("creator_share_bps", "platform_share_bps"):
        return type(value) is int and 0 <= value <= 10000
    if name == "shareable_classes":
        return (isinstance(value, list) and 1 <= len(value) == len(set(value))
                and all(item in REVENUE_SOURCE_CLASSES and item != "ticket_face_value" for item in value))
    if name == "pool_rounding":
        return value in money.ROUNDING_MODES
    if name == "allocation_method":
        return value == ALLOCATION_METHOD
    if name == "allocation_basis":
        return value in policy.CREATOR_POOL_BASES
    if name == "hold_policy":
        return (isinstance(value, dict) and set(value) == {"hold_days"} and type(value["hold_days"]) is int
                and 1 <= value["hold_days"] <= 366)
    # NOT_APPLICABLE_ONLY: the only supported form names why the rule does not apply.
    return isinstance(value, dict) and set(value) == {"not_applicable"} and isinstance(value["not_applicable"], str) \
        and CODE.fullmatch(value["not_applicable"]) is not None


def check(parameters, *, complete):
    """Refuse a malformed document; with `complete`, also any null (`parameter_not_approved`) parameter."""
    if not isinstance(parameters, dict) or set(parameters) != set(PARAMETERS):
        raise PolicyRefused("policy_malformed")
    missing = [name for name in PARAMETERS if parameters[name] is None]
    unsupported = [name for name in PARAMETERS if parameters[name] is not None and not _valid(name, parameters[name])]
    if unsupported:
        raise PolicyRefused("parameter_unsupported", unsupported)
    if complete and missing:
        raise PolicyRefused("parameter_not_approved", missing)
    if not missing and parameters["creator_share_bps"] + parameters["platform_share_bps"] != 10000:
        raise PolicyRefused("parameter_unsupported", ["creator_share_bps", "platform_share_bps"])
    return parameters


def agree(parameters):
    """Refuse a complete version that disagrees with the owner-approved creator-pool values (DEC-P2-27 O11)."""
    try:
        rules = policy.creator_pool_rules()
    except policy.PolicyUnavailable:
        raise PolicyRefused("policy_file_unavailable") from None
    differs = [name for name, ok in (
        ("pool_rounding", parameters["pool_rounding"] == rules["rounding_mode"]),
        ("allocation_basis", parameters["allocation_basis"] == rules["allocation_basis"]),
        ("shareable_classes", set(parameters["shareable_classes"]) <= set(rules["shareable_source_classes"])),
        ("hold_policy", parameters["hold_policy"] == {"hold_days": rules["allocation_hold_days"]})) if not ok]
    if differs:
        raise PolicyRefused("parameter_not_approved", differs)
    return rules


def draft(parameters, *, label, author_id):
    """A new draft version. Parameters may be null here; they can never be changed afterwards."""
    if not isinstance(label, str) or not LABEL.fullmatch(label):
        raise PolicyRefused("policy_malformed")
    check(parameters, complete=False)
    return SharingPolicyVersion.objects.create(label=label, parameters=parameters,
                                               content_hash=content_hash(parameters), author_id=author_id)


def submit(version_id, *, actor_id):
    with transaction.atomic():
        version = SharingPolicyVersion.objects.select_for_update().get(pk=version_id)
        if version.status != SharingPolicyVersion.Status.DRAFT:
            raise PolicyRefused("policy_state")
        if version.author_id != actor_id:
            raise PolicyRefused("not_author")
        version.status = SharingPolicyVersion.Status.SUBMITTED
        version.save(update_fields=["status"])
    return version


def require_approver(approver_id):
    """The approver's `fin_policy_approver` grant under step-up (DR-FIN-06, DR-FIN-41). Finance grants and the Identity
    step-up proof are not built, so every approval is refused here."""
    raise PolicyRefused("approver_authority_unavailable")


def approve(version_id, *, approver_id, evidence_ref, effective_from, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        version = SharingPolicyVersion.objects.select_for_update().get(pk=version_id)
        if version.status != SharingPolicyVersion.Status.SUBMITTED:
            raise PolicyRefused("policy_state")
        if approver_id == version.author_id:
            raise PolicyRefused("self_approval")
        if not isinstance(evidence_ref, str) or not EVIDENCE.fullmatch(evidence_ref):
            raise PolicyRefused("independent_evidence_missing")
        if effective_from is None or effective_from <= now:
            raise PolicyRefused("retroactive_effect")
        if content_hash(version.parameters) != version.content_hash:
            raise PolicyRefused("policy_tampered")
        agree(check(version.parameters, complete=True))
        current = SharingPolicyVersion.objects.select_for_update().filter(
            environment=version.environment, status=SharingPolicyVersion.Status.APPROVED).first()
        if current is not None and effective_from <= current.effective_from:
            raise PolicyRefused("effective_overlap")  # the new version must start after the one it replaces
        require_approver(approver_id)
        if current is not None:
            # The version in force keeps applying until the new one starts, then never again.
            current.status, current.effective_until = SharingPolicyVersion.Status.SUPERSEDED, effective_from
            current.save(update_fields=["status", "effective_until"])
        version.status = SharingPolicyVersion.Status.APPROVED
        version.approver_id, version.independent_evidence_ref = approver_id, evidence_ref
        version.effective_from, version.approved_at = effective_from, now
        version.save(update_fields=["status", "approver_id", "independent_evidence_ref", "effective_from",
                                    "approved_at"])
    return version


IN_FORCE_STATUSES = (SharingPolicyVersion.Status.APPROVED, SharingPolicyVersion.Status.SUPERSEDED)


def in_force(now, environment="sandbox_fixture"):
    """The one version in force at `now`: approved or superseded, started, and not yet ended. Windows never overlap
    (approval supersedes the previous version at the new start), so there is at most one; more is refused."""
    candidates = list(SharingPolicyVersion.objects.filter(environment=environment, status__in=IN_FORCE_STATUSES,
                                                          effective_from__lte=now)
                      .filter(Q(effective_until__isnull=True) | Q(effective_until__gt=now))[:2])
    if len(candidates) > 1:
        raise PolicyRefused("policy_overlap")
    return candidates[0] if candidates else None


def active_parameters(version, now):
    """The parameters of the version in force at `now`, untampered and re-checked in full; or PolicyRefused."""
    if version.environment != "sandbox_fixture":
        raise PolicyRefused("policy_environment")
    if version.status not in IN_FORCE_STATUSES:
        raise PolicyRefused("policy_not_approved")
    if version.approver_id is None or version.approver_id == version.author_id or not version.independent_evidence_ref:
        raise PolicyRefused("policy_not_approved")
    if version.effective_from is None or version.effective_from > now:
        raise PolicyRefused("policy_not_effective")
    current = in_force(now, version.environment)
    if current is None or current.pk != version.pk:
        raise PolicyRefused("policy_not_in_force")  # superseded, or not the version this instant falls in
    if content_hash(version.parameters) != version.content_hash:
        raise PolicyRefused("policy_tampered")
    parameters = check(version.parameters, complete=True)
    agree(parameters)
    return parameters

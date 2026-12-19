"""Period close by two different Finance staff (DEC-P2-30 P7; DR-FIN-13; FIN control model section 3, "Period close").

Periods are calendar months in UTC (`finance_periods.period`). A period closes once and never reopens:

1. A `fin_preparer` requests the close: the period moves open -> closing (PeriodCloseRequest).
2. A different `fin_approver` approves it: the period moves closing -> closed (PeriodCloseApproval).

Neither step is allowed before `close_lag_days` (5) full days after the month's end, and both need the actor's grant
under MFA and step-up (service/authority.py). The ledger refuses every posting into a closed period
(service/ledger.py `post`), and `ledger.advance_period` refuses to move a period without the matching request or
approval row, so this module is the only way to close one. Every step and staff read is audited in its transaction.

HTTP path (issues 314 and 317): service/staff_api.py, reached only from the Gateway behind its closed `finance`
capability, with the Identity step-up purposes `finance.period_close_request` and `finance.period_close_approval`
(each issued and accepted for one action digest only) attested in the Gateway's signed envelope.
"""
from datetime import timedelta
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from . import authority, ledger, policy
from .models import FinanceAuthorityAudit, Period, PeriodCloseApproval, PeriodCloseRequest

REQUEST_PURPOSE = "finance.period_close_request"
APPROVAL_PURPOSE = "finance.period_close_approval"
READ_GRANTS = ("fin_preparer", "fin_approver", "fin_auditor")


class PeriodRefused(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def is_calendar_month_utc(period):
    """The period runs from 00:00 UTC on the first of a month to 00:00 UTC on the first of the next."""
    start, end = period.starts_at, period.ends_at
    if start.utcoffset() != timedelta(0) or end.utcoffset() != timedelta(0):
        return False
    first = start.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    following = first.replace(year=first.year + first.month // 12, month=first.month % 12 + 1)
    return start == first and end == following


def earliest_close(period, rules):
    return period.ends_at + timedelta(days=rules["close_lag_days"])


def _checked(period_id, rules, now):
    try:
        period_id = UUID(str(period_id))
    except ValueError:
        raise PeriodRefused("invalid_request") from None
    period = Period.objects.select_for_update().select_related("book").filter(pk=period_id).first()
    if period is None:
        raise PeriodRefused("period_unknown")
    if period.book.environment != "sandbox":
        raise PeriodRefused("book_environment_refused")
    if rules["period"] == "calendar_month_utc" and not is_calendar_month_utc(period):
        raise PeriodRefused("period_not_calendar_month")
    if now < earliest_close(period, rules):
        raise PeriodRefused("close_lag_not_elapsed")
    return period


def _audit(kind, actor_id, period):
    FinanceAuthorityAudit.objects.create(kind=kind, actor_id=actor_id, subject_type="period", subject_id=period.id)


def request_close(proof, period_id, *, now=None):
    """Step 1, by a `fin_preparer`: open -> closing."""
    rules = policy.period_rules()
    now = now or timezone.now()
    authority.require_grant(proof, rules["close_by"][0], REQUEST_PURPOSE, period_id, {"period_id": str(period_id)})
    with transaction.atomic():
        period = _checked(period_id, rules, now)
        if period.state != Period.State.OPEN:
            raise PeriodRefused("period_not_open")
        PeriodCloseRequest.objects.create(period=period, requested_by=proof.actor_id, requested_at=now)
        period = ledger.advance_period(period, now=now)
        _audit("period_close_requested", proof.actor_id, period)
    return period


def approve_close(proof, period_id, *, now=None):
    """Step 2, by a different `fin_approver`: closing -> closed. Never reopened."""
    rules = policy.period_rules()
    now = now or timezone.now()
    authority.require_grant(proof, rules["close_by"][1], APPROVAL_PURPOSE, period_id, {"period_id": str(period_id)})
    with transaction.atomic():
        period = _checked(period_id, rules, now)
        if period.state != Period.State.CLOSING:
            raise PeriodRefused("period_closed" if period.state == Period.State.CLOSED else "close_not_requested")
        request = PeriodCloseRequest.objects.get(period=period)
        if request.requested_by == proof.actor_id:
            raise PeriodRefused("second_person_required")
        PeriodCloseApproval.objects.create(period=period, requested_by=request.requested_by,
                                           approved_by=proof.actor_id, approved_at=now)
        period = ledger.advance_period(period, now=now)
        _audit("period_close_approved", proof.actor_id, period)
    return period


def period_view(period, rules):
    request = getattr(period, "close_request", None)  # a missing reverse one-to-one is an AttributeError
    approval = getattr(period, "close_approval", None)
    return {"id": str(period.id), "book_id": str(period.book_id), "label": period.label,
            "starts_at": period.starts_at.isoformat(), "ends_at": period.ends_at.isoformat(), "state": period.state,
            "earliest_close_at": earliest_close(period, rules).isoformat(),
            "close_requested_by": None if request is None else str(request.requested_by),
            "close_approved_by": None if approval is None else str(approval.approved_by),
            "closed_at": None if period.closed_at is None else period.closed_at.isoformat()}


def list_periods(proof, book_id=None, *, limit=100):
    """Staff read of one sandbox book's periods, or of every sandbox book's when `book_id` is None: an MFA
    administrator holding a preparer, approver or auditor grant. Audited."""
    rules = policy.period_rules()
    policy.authority_rules()
    authority.require_administrator(proof)
    if not any(authority.holds(proof.actor_id, grant) for grant in READ_GRANTS):
        raise authority.AuthorityRefused("grant_required")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise PeriodRefused("invalid_request")
    if book_id is not None:
        try:
            book_id = UUID(str(book_id))
        except ValueError:
            raise PeriodRefused("invalid_request") from None
    query = Period.objects.filter(book__environment="sandbox")
    if book_id is not None:
        query = query.filter(book_id=book_id)
    query = query.select_related("close_request", "close_approval").order_by("starts_at", "book_id", "id")
    with transaction.atomic():
        rows = [period_view(period, rules) for period in query[:limit]]
        FinanceAuthorityAudit.objects.create(kind="period_list_read", actor_id=proof.actor_id, subject_type="book",
                                             subject_id=book_id)
    return rows

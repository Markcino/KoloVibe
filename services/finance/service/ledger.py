"""The one way to write the ledger (DR-FIN-03; INV-01, 02, 04, 07, 08, 09, 21).

`post` validates a whole journal and writes it atomically: every posting is positive, uses its account's currency
and book, debits equal credits per currency, the period is not closed, the idempotency key takes effect once, and
the journal joins the book's hash chain. `reverse` writes the exact contra of a journal, at most once. Nothing here
updates or deletes a journal or posting; the database refuses that as well (migration 0003).

This module has no HTTP surface and no actor: commands and approvals that call it arrive in later slices, each with
its own authorization and separation of duties.
"""
import hashlib
import json
from collections import defaultdict

from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from . import policy
from .models import (Account, BalanceProjection, Book, Currency, Journal, Period, PeriodCloseApproval,
                     PeriodCloseRequest, Posting)

GENESIS = "0" * 64
MAX_POSTINGS = 200


class LedgerError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


# ---- set-up -----------------------------------------------------------------------------------------------------------
def sync_currencies():
    """Create the currencies the policy file lists. An exponent can never change once a currency exists."""
    with transaction.atomic():
        for code, exponent in policy.currencies().items():
            currency, _ = Currency.objects.get_or_create(code=code, defaults={"minor_exponent": exponent})
            if currency.minor_exponent != exponent:
                raise LedgerError("currency_exponent_changed")


def approved_currency(code):
    if code not in policy.currencies():
        raise LedgerError("currency_not_approved")
    currency = Currency.objects.filter(code=code).first()
    if currency is None:
        raise LedgerError("currency_not_synced")
    return currency


def create_sandbox_book(label, base_currency):
    return Book.objects.create(label=label, base_currency=approved_currency(base_currency))


def open_account(book, *, code, name, type, currency, subledger_key=""):
    account = Account.objects.create(book=book, code=code, name=name, type=type,
                                     currency=approved_currency(currency), subledger_key=subledger_key)
    BalanceProjection.objects.create(account=account)
    return account


def open_period(book, label, starts_at, ends_at):
    if book.periods.filter(starts_at__lt=ends_at, ends_at__gt=starts_at).exists():
        raise LedgerError("period_overlap")
    return Period.objects.create(book=book, label=label, starts_at=starts_at, ends_at=ends_at)


NEXT_PERIOD_STATE = {Period.State.OPEN: Period.State.CLOSING, Period.State.CLOSING: Period.State.CLOSED}


def advance_period(period, *, now=None):
    """open -> closing -> closed. A closed period never reopens. DEC-P2-30 P7 (DR-FIN-13): a period moves to closing
    only with a preparer's PeriodCloseRequest and to closed only with a different approver's PeriodCloseApproval,
    which service/periods.py writes under their grants; without the row nothing moves."""
    with transaction.atomic():
        period = Period.objects.select_for_update().get(pk=period.pk)
        target = NEXT_PERIOD_STATE.get(period.state)
        if target is None:
            raise LedgerError("period_closed")
        evidence = PeriodCloseRequest if target == Period.State.CLOSING else PeriodCloseApproval
        if not evidence.objects.filter(period=period).exists():
            raise LedgerError("period_close_unapproved")
        period.state = target
        period.closed_at = (now or timezone.now()) if target == Period.State.CLOSED else None
        period.save(update_fields=["state", "closed_at"])
    return period


# ---- posting ----------------------------------------------------------------------------------------------------------
def _lines(book, postings):
    """Validate (account, side, amount_minor) lines; return them with each account's currency, in a stable order."""
    if not isinstance(postings, (list, tuple)) or not 2 <= len(postings) <= MAX_POSTINGS:
        raise LedgerError("posting_count")
    lines, totals = [], defaultdict(lambda: {"debit": 0, "credit": 0})
    for account, side, amount in postings:
        if not isinstance(account, Account) or account.book_id != book.id:
            raise LedgerError("account_not_in_book")
        if side not in Posting.Side.values:
            raise LedgerError("posting_side")
        if type(amount) is not int or not 0 < amount < 2**63:
            raise LedgerError("posting_amount")
        totals[account.currency_id][side] += amount
        lines.append((account, side, amount))
    for currency, sums in totals.items():
        if sums["debit"] != sums["credit"]:
            raise LedgerError("journal_unbalanced")
    return sorted(lines, key=lambda line: (str(line[0].id), line[1], line[2]))


def _content(book, kind, template, period, source_ref, policy_hashes, reverses, lines):
    return {"book": str(book.id), "kind": kind, "template": template, "period": str(period.id),
            "source_ref": source_ref, "policy_hashes": list(policy_hashes),
            "reverses": None if reverses is None else str(reverses.id),
            "postings": [[str(account.id), side, amount, account.currency_id] for account, side, amount in lines]}


def journal_hash(journal_content, seq, created_at, prev_hash):
    return _sha(_canonical({"prev_hash": prev_hash, "seq": seq, "created_at": created_at.isoformat(),
                            "content": journal_content}))


def post(book, *, kind, template, period, idempotency_key, postings, source_ref="", policy_hashes=(),
         reverses=None):
    """Write one balanced journal, or return the identical one already written under the same key."""
    if not isinstance(idempotency_key, str) or not 16 <= len(idempotency_key) <= 128:
        raise LedgerError("idempotency_key")
    for text, limit in ((kind, 40), (template, 40)):
        if not isinstance(text, str) or not 1 <= len(text) <= limit:
            raise LedgerError("journal_label")
    if not isinstance(source_ref, str) or len(source_ref) > 128:
        raise LedgerError("journal_label")
    if not all(isinstance(h, str) and len(h) == 64 for h in policy_hashes):
        raise LedgerError("policy_hash")
    lines = _lines(book, postings)
    content = _content(book, kind, template, period, source_ref, policy_hashes, reverses, lines)
    digest = _sha(_canonical(content))
    try:
        with transaction.atomic():
            if connection.vendor == "postgresql":
                # PostgreSQL serializes the gap-free chain without granting the runtime role UPDATE on an immutable
                # Book row. A collision only serializes unrelated books; it cannot interleave the same book's writers.
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"finance:{book.pk}"])
                locked = Book.objects.get(pk=book.pk)
            else:
                locked = Book.objects.select_for_update().get(pk=book.pk)
            existing = Journal.objects.filter(book=locked, idempotency_key=idempotency_key).first()
            if existing is not None:
                if existing.content_digest != digest:
                    raise LedgerError("idempotency_conflict")
                return existing
            current = Period.objects.select_for_update().filter(pk=period.pk, book=locked).first()
            if current is None:
                raise LedgerError("period_not_in_book")
            if current.state == Period.State.CLOSED:
                raise LedgerError("period_closed")
            if reverses is not None and (reverses.book_id != locked.id or reverses.reverses_id is not None):
                raise LedgerError("reversal_target")
            last = Journal.objects.filter(book=locked).order_by("-seq").only("seq", "hash").first()
            seq, prev_hash = (last.seq + 1, last.hash) if last else (1, GENESIS)
            created_at = timezone.now()
            journal = Journal.objects.create(
                book=locked, seq=seq, kind=kind, template=template, period=current, reverses=reverses,
                idempotency_key=idempotency_key, content_digest=digest, source_ref=source_ref,
                policy_hashes=list(policy_hashes), created_at=created_at, prev_hash=prev_hash,
                hash=journal_hash(content, seq, created_at, prev_hash))
            Posting.objects.bulk_create([Posting(journal=journal, account=account, side=side, amount_minor=amount,
                                                 currency_id=account.currency_id) for account, side, amount in lines])
            for account, side, amount in lines:
                projection = BalanceProjection.objects.select_for_update().get(account=account)
                projection.balance_minor += amount if side == Posting.Side.DEBIT else -amount
                projection.as_of_seq = seq
                projection.save(update_fields=["balance_minor", "as_of_seq"])
            return journal
    except IntegrityError:
        # A concurrent writer took the key, or the original already has a reversal (unique reverses_id).
        raise LedgerError("idempotency_conflict" if reverses is None else "already_reversed") from None


def reverse(journal, *, period, idempotency_key, source_ref=""):
    """The exact contra of `journal` (INV-08): same accounts and amounts, opposite sides, linked and unique."""
    if Journal.objects.filter(reverses=journal).exclude(idempotency_key=idempotency_key).exists():
        raise LedgerError("already_reversed")
    flipped = [(p.account, Posting.Side.CREDIT if p.side == Posting.Side.DEBIT else Posting.Side.DEBIT,
                p.amount_minor) for p in journal.postings.select_related("account")]
    return post(journal.book, kind="reversal", template="T11", period=period, idempotency_key=idempotency_key,
                postings=flipped, source_ref=source_ref or str(journal.id),
                policy_hashes=journal.policy_hashes, reverses=journal)


def balance(account):
    """Authoritative balance: debits minus credits, summed from postings (INV-03)."""
    total = 0
    for side, amount in account.postings.values_list("side", "amount_minor"):
        total += amount if side == Posting.Side.DEBIT else -amount
    return total

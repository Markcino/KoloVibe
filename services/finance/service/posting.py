"""Post one journal from a reviewed posting template (DR-FIN-04, DR-FIN-11, DR-FIN-12; owner ruling X-01, decision J).

A template in the policy file (`business_event_templates[name]`) names the sandbox book, the journal kind and label,
and its lines: an account code, a side and which named amount each line posts. The caller supplies only amounts; the
template decides accounts and sides. A missing or malformed template, book or account raises PolicyUnavailable and
writes nothing. The ledger still checks balance, period and idempotency.
"""
import hashlib
import json

from . import ledger, policy
from .models import Account, Book, Period


def template_hash(entry):
    return hashlib.sha256(json.dumps(entry, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def post_template(name, *, idempotency_key, occurred_at, currency, amounts, reference):
    """Write the journal for `amounts` under template `name`; call inside the caller's transaction."""
    entry = policy.template(name)
    book = Book.objects.filter(label=entry["book"], environment=Book.Environment.SANDBOX).first()
    if book is None:
        raise policy.PolicyUnavailable("book")
    period = Period.objects.filter(book=book, starts_at__lte=occurred_at, ends_at__gt=occurred_at
                                   ).exclude(state=Period.State.CLOSED).first()
    if period is None:
        raise ledger.LedgerError("period_unavailable")
    approved = ledger.approved_currency(currency)
    postings = []
    for line in entry["lines"]:
        if line["amount"] not in amounts:
            raise policy.PolicyUnavailable("business_event_templates")
        amount = amounts[line["amount"]]
        if amount == 0:
            continue  # a zero line carries nothing; the remaining lines must still balance
        account = Account.objects.filter(book=book, code=line["account"], currency=approved).first()
        if account is None:
            raise policy.PolicyUnavailable("account")
        postings.append((account, line["side"], amount))
    return ledger.post(book, kind=entry["kind"], template=entry["template"], period=period,
                       idempotency_key=idempotency_key, postings=postings, source_ref=reference,
                       policy_hashes=[template_hash(entry)])

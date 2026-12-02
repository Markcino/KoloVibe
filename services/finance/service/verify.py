"""Ledger verifier (INV-01, 03, 04, 08, 21): recompute what the ledger claims, from the stored rows alone.

For each book, journals must run 1..n without a gap; each `prev_hash` must be the previous journal's hash and each
`hash` must recompute from the stored content; every journal must balance per currency; every posting must use its
account's currency and book; a reversal must be the exact contra of its original; and every balance projection must
equal the sum of its account's postings. The result lists problems by journal or account id, never amounts.
"""
from collections import defaultdict

from .ledger import GENESIS, _canonical, _sha, journal_hash
from .models import Account, Book, Journal, Posting


def _content(journal, postings):
    lines = sorted(((str(p.account_id), p.side, p.amount_minor, p.currency_id) for p in postings),
                   key=lambda line: (line[0], line[1], line[2]))
    return {"book": str(journal.book_id), "kind": journal.kind, "template": journal.template,
            "period": str(journal.period_id), "source_ref": journal.source_ref,
            "policy_hashes": list(journal.policy_hashes),
            "reverses": None if journal.reverses_id is None else str(journal.reverses_id),
            "postings": [list(line) for line in lines]}


def _signature(postings):
    return sorted((p.account_id, p.side, p.amount_minor) for p in postings)


def _flip(signature):
    return sorted((account, "credit" if side == "debit" else "debit", amount) for account, side, amount in signature)


def verify_book(book):
    problems = []
    accounts = {a.id: a for a in Account.objects.filter(book=book)}
    postings = defaultdict(list)
    for posting in Posting.objects.filter(journal__book=book).order_by("id"):
        postings[posting.journal_id].append(posting)
    expected_seq, prev_hash, journals = 1, GENESIS, {}
    for journal in Journal.objects.filter(book=book).order_by("seq"):
        rows = postings.get(journal.id, [])
        journals[journal.id] = rows
        if journal.seq != expected_seq:
            problems.append(("sequence_gap", str(journal.id)))
            expected_seq = journal.seq
        expected_seq += 1
        if journal.prev_hash != prev_hash:
            problems.append(("chain_broken", str(journal.id)))
        content = _content(journal, rows)
        if journal.content_digest != _sha(_canonical(content)):
            problems.append(("content_altered", str(journal.id)))
        if journal.hash != journal_hash(content, journal.seq, journal.created_at, journal.prev_hash):
            problems.append(("hash_mismatch", str(journal.id)))
        prev_hash = journal.hash
        totals = defaultdict(int)
        for posting in rows:
            account = accounts.get(posting.account_id)
            if account is None or account.currency_id != posting.currency_id or posting.amount_minor <= 0:
                problems.append(("posting_invalid", str(journal.id)))
            totals[posting.currency_id] += posting.amount_minor if posting.side == "debit" else -posting.amount_minor
        if len(rows) < 2 or any(totals.values()):
            problems.append(("journal_unbalanced", str(journal.id)))
    for journal in Journal.objects.filter(book=book, reverses__isnull=False):
        original = journals.get(journal.reverses_id)
        if original is None or _signature(journals[journal.id]) != _flip(_signature(original)):
            problems.append(("reversal_not_exact", str(journal.id)))
    sums = defaultdict(int)
    for rows in journals.values():
        for posting in rows:
            sums[posting.account_id] += posting.amount_minor if posting.side == "debit" else -posting.amount_minor
    for account in accounts.values():
        projection = getattr(account, "projection", None)
        if projection is None or projection.balance_minor != sums[account.id]:
            problems.append(("projection_mismatch", str(account.id)))
    return problems


def verify_all():
    return {str(book.id): verify_book(book) for book in Book.objects.order_by("created_at")}

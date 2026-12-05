"""Provider-neutral sandbox payment boundary (FP-PAY PAY-R-001/002/003/005/014).

The only loadable implementation is the deterministic sandbox adapter. A live provider, a live key, and a live
activation path do not exist. Future adapters must implement verification over raw bytes before parsing and must be
injected only by separately reviewed code; no settings flag can silently make one available.
"""
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from typing import Protocol

from . import policy
from .models import Payment, PaymentProviderOutcome


def canonical_hash(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class ProviderSubmission:
    provider_reference: str
    idempotency_key: str
    request_hash: str


@dataclass(frozen=True)
class ProviderOutcome:
    event_id: str
    provider_reference: str
    state: str
    amount_minor: int
    currency: str
    occurred_at: datetime
    reason_code: str = ""

    def digest(self):
        value = asdict(self)
        value["occurred_at"] = self.occurred_at.isoformat()
        return canonical_hash(value)


@dataclass(frozen=True)
class ReconciliationEntry:
    provider_reference: str
    state: str
    amount_minor: int
    currency: str
    occurred_at: datetime
    reason_code: str = ""

    def value(self):
        value = asdict(self)
        value["occurred_at"] = self.occurred_at.isoformat()
        return value


class PaymentProvider(Protocol):
    name: str

    def submit(self, payment: Payment, *, now: datetime) -> ProviderSubmission:
        """Create or retrieve one provider submission. Implementations must be idempotent by the returned key."""

    def verify_webhook(self, raw_body: bytes, headers: object, *, now: datetime) -> ProviderOutcome:
        """Verify the raw signature first, then parse and return one normalized terminal outcome."""

    def retrieve(self, provider_reference: str) -> ProviderOutcome:
        """Retrieve the authoritative provider outcome for server-side comparison."""

    def parse_reconciliation_statement(self, raw_body: bytes, *, reconciliation_date) -> list[ReconciliationEntry]:
        """Parse an independently supplied provider statement; never synthesize it from accepted Finance outcomes."""


class SandboxPaymentProvider:
    """Closed deterministic adapter. It cannot accept a real webhook or contact an external provider."""
    name = "sandbox"
    # Adapter safety bound only: this is not a provider settlement, webhook-tolerance or business policy.
    max_future_clock_skew = timedelta(minutes=5)

    def submit(self, payment, *, now):
        content = {
            "payment_id": str(payment.id),
            "order_id": str(payment.order_id),
            "amount_minor": payment.amount_minor,
            "currency": payment.currency,
        }
        return ProviderSubmission(
            provider_reference=f"sandbox:{payment.id}",
            idempotency_key=f"payment:{payment.id}",
            request_hash=canonical_hash(content),
        )

    def verify_webhook(self, raw_body, headers, *, now):
        # The sandbox has no webhook key or transport. Real signature verification belongs in a future reviewed
        # adapter; accepting arbitrary bytes here would weaken the fail-closed boundary.
        raise policy.PolicyUnavailable("payment_provider_webhook")

    def retrieve(self, provider_reference):
        outcome = PaymentProviderOutcome.objects.filter(
            provider=self.name, provider_reference=provider_reference
        ).select_related("payment").first()
        if outcome is None:
            raise policy.PolicyUnavailable("payment_provider_outcome")
        return ProviderOutcome(
            event_id=outcome.event_id,
            provider_reference=outcome.provider_reference,
            state=outcome.state,
            amount_minor=outcome.amount_minor,
            currency=outcome.currency,
            occurred_at=outcome.occurred_at,
            reason_code=outcome.reason_code,
        )

    def outcome(self, payment, state, *, reason_code, now):
        existing = PaymentProviderOutcome.objects.filter(payment=payment).first()
        terminal_reason = reason_code if state == "failed" else ""
        if (existing is not None and existing.state == state
                and existing.reason_code == terminal_reason):
            return ProviderOutcome(
                event_id=existing.event_id,
                provider_reference=existing.provider_reference,
                state=existing.state,
                amount_minor=existing.amount_minor,
                currency=existing.currency,
                occurred_at=existing.occurred_at,
                reason_code=existing.reason_code,
            )
        return ProviderOutcome(
            event_id=f"sandbox:{payment.id}:{state}",
            provider_reference=f"sandbox:{payment.id}",
            state=state,
            amount_minor=payment.amount_minor,
            currency=payment.currency,
            occurred_at=now,
            reason_code=terminal_reason,
        )

    def parse_reconciliation_statement(self, raw_body, *, reconciliation_date):
        """Sandbox statements are a test/import envelope, never Finance's accepted outcome table."""
        if not isinstance(raw_body, bytes):
            raise ValueError("provider_statement")
        try:
            body = json.loads(raw_body)
        except (TypeError, UnicodeDecodeError, ValueError):
            raise ValueError("provider_statement") from None
        if (not isinstance(body, dict)
                or set(body) != {"provider", "reconciliation_date", "entries"}
                or body["provider"] != self.name
                or body["reconciliation_date"] != reconciliation_date.isoformat()
                or not isinstance(body["entries"], list)):
            raise ValueError("provider_statement")
        entries = []
        for raw in body["entries"]:
            if (not isinstance(raw, dict)
                    or set(raw) != {"provider_reference", "state", "amount_minor", "currency",
                                    "occurred_at", "reason_code"}):
                raise ValueError("provider_statement")
            try:
                occurred_at = datetime.fromisoformat(raw["occurred_at"].replace("Z", "+00:00"))
            except (AttributeError, TypeError, ValueError):
                raise ValueError("provider_statement") from None
            if occurred_at.tzinfo is None:
                raise ValueError("provider_statement")
            entries.append(ReconciliationEntry(
                provider_reference=raw["provider_reference"],
                state=raw["state"],
                amount_minor=raw["amount_minor"],
                currency=raw["currency"],
                occurred_at=occurred_at,
                reason_code=raw["reason_code"],
            ))
        return entries


def sandbox_provider(name="sandbox"):
    """Return the sole loadable adapter. No live adapter can be selected through policy or a settings flag."""
    if name != SandboxPaymentProvider.name:
        raise policy.PolicyUnavailable("payment_provider")
    return SandboxPaymentProvider()

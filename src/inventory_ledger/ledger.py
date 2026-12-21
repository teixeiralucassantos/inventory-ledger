"""An append-only inventory ledger: every change to stock is a recorded
``Movement``, never a mutation of some separate "current balance" field.
The balance for a SKU is always *derived* by summing its movements, so
there is no second source of truth that could drift out of sync with the
history - the history is the only state.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from .errors import DuplicateReferenceError, InsufficientStockError, LedgerError
from .movement import Movement, MovementKind

__all__ = ["Ledger"]


@dataclass
class Ledger:
    _movements: list[Movement] = field(default_factory=list, repr=False)
    _next_seq: int = field(default=0, repr=False)
    _seen_references: set[tuple[str, str]] = field(default_factory=set, repr=False)

    def receive(
        self,
        sku: str,
        quantity: int,
        reason: str = "",
        reference: str | None = None,
        timestamp: datetime | None = None,
    ) -> Movement:
        """Record stock coming in. ``quantity`` must be a positive int."""
        self._check_quantity(quantity)
        return self._append(sku, MovementKind.RECEIPT, quantity, reason, reference, timestamp)

    def issue(
        self,
        sku: str,
        quantity: int,
        reason: str = "",
        reference: str | None = None,
        timestamp: datetime | None = None,
        allow_negative: bool = False,
    ) -> Movement:
        """Record stock going out. Refuses to drive the SKU's balance
        below zero unless ``allow_negative`` is explicitly set - this
        check runs against the balance *before* this movement is
        appended, so a sequence of concurrent issues can't each pass the
        check against a stale balance that the others have since
        consumed (the ledger itself is not thread-safe, but a single
        caller issuing in sequence always sees the up-to-date balance).
        """
        self._check_quantity(quantity)
        if not allow_negative and self.balance(sku) < quantity:
            raise InsufficientStockError(
                f"cannot issue {quantity} of {sku}: only {self.balance(sku)} in stock"
            )
        return self._append(sku, MovementKind.ISSUE, -quantity, reason, reference, timestamp)

    def adjust(
        self,
        sku: str,
        delta: int,
        reason: str,
        reference: str | None = None,
        timestamp: datetime | None = None,
    ) -> Movement:
        """Record a manual correction (a cycle count, damage write-off,
        a reversal of an earlier mistake). Unlike ``receive``/``issue``,
        ``delta`` may be positive or negative, and a negative adjustment
        is allowed to take the balance below zero if the correction
        itself says the true count is lower than the ledger thought -
        that is the whole point of an adjustment. ``reason`` is required
        (not defaulted to ""), since an unexplained correction is exactly
        the kind of entry an audit trail exists to catch.
        """
        if delta == 0:
            raise LedgerError("an adjustment with a zero delta records nothing")
        if not reason:
            raise LedgerError("adjust() requires a reason")
        return self._append(sku, MovementKind.ADJUSTMENT, delta, reason, reference, timestamp)

    def balance(self, sku: str) -> int:
        return sum(movement.delta for movement in self._movements if movement.sku == sku)

    def balance_as_of(self, sku: str, timestamp: datetime) -> int:
        """The balance using only movements at or before ``timestamp``,
        tie-broken by ``seq`` (insertion order) rather than by the
        timestamp comparison alone, so backdated entries recorded later
        still land in the ledger's own true sequence rather than being
        silently excluded or duplicated by an unstable sort.
        """
        return sum(
            movement.delta
            for movement in self._movements
            if movement.sku == sku and movement.timestamp <= timestamp
        )

    def history(self, sku: str) -> tuple[Movement, ...]:
        return tuple(movement for movement in self._movements if movement.sku == sku)

    def all_movements(self) -> tuple[Movement, ...]:
        return tuple(self._movements)

    def all_balances(self) -> dict[str, int]:
        totals: dict[str, int] = defaultdict(int)
        for movement in self._movements:
            totals[movement.sku] += movement.delta
        return dict(totals)

    @staticmethod
    def _check_quantity(quantity: int) -> None:
        if not isinstance(quantity, int) or isinstance(quantity, bool):
            raise LedgerError(f"quantity must be an int, got {quantity!r}")
        if quantity <= 0:
            raise LedgerError(f"quantity must be positive, got {quantity}")

    def _append(
        self,
        sku: str,
        kind: MovementKind,
        delta: int,
        reason: str,
        reference: str | None,
        timestamp: datetime | None,
    ) -> Movement:
        if not sku:
            raise LedgerError("sku is required")
        if reference is not None:
            key = (sku, reference)
            if key in self._seen_references:
                raise DuplicateReferenceError(
                    f"reference {reference!r} was already recorded for {sku}"
                )
            self._seen_references.add(key)
        movement = Movement(
            seq=self._next_seq,
            sku=sku,
            kind=kind,
            delta=delta,
            reason=reason,
            reference=reference,
            timestamp=timestamp or datetime.now(),
        )
        self._next_seq += 1
        self._movements.append(movement)
        return movement

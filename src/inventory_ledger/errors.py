"""Errors raised by the ledger."""

from __future__ import annotations

__all__ = ["DuplicateReferenceError", "InsufficientStockError", "LedgerError"]


class LedgerError(ValueError):
    pass


class InsufficientStockError(LedgerError):
    pass


class DuplicateReferenceError(LedgerError):
    pass

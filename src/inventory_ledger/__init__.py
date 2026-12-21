"""Inventory stock control with an auditable, append-only ledger of
movements - the balance is always derived from history, never stored
separately."""

from .errors import DuplicateReferenceError, InsufficientStockError, LedgerError
from .ledger import Ledger
from .movement import Movement, MovementKind

__version__ = "0.1.0"

__all__ = [
    "DuplicateReferenceError",
    "InsufficientStockError",
    "Ledger",
    "LedgerError",
    "Movement",
    "MovementKind",
]

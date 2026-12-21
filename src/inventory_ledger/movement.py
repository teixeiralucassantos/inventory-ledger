"""A single, immutable ledger entry."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

__all__ = ["Movement", "MovementKind"]


class MovementKind(Enum):
    RECEIPT = "receipt"
    ISSUE = "issue"
    ADJUSTMENT = "adjustment"


@dataclass(frozen=True)
class Movement:
    """One append-only ledger entry. ``seq`` is the ledger's own
    insertion order, independent of ``timestamp`` - two movements can
    share a timestamp (or be backdated out of order) and ``seq`` is still
    what breaks ties consistently, since it is assigned once and never
    reused or reordered."""

    seq: int
    sku: str
    kind: MovementKind
    delta: int
    reason: str
    reference: str | None
    timestamp: datetime

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class Case:
    """A single investigation case."""

    id: str
    image_path: str
    status: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class Transaction:
    """A POS transaction line associated with a case."""

    id: int
    case_id: str
    product_name: str
    quantity: int
    price: float
    occurred_at: datetime

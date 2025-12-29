from __future__ import annotations

from enum import Enum


class Decision(str, Enum):
    """Possible outcomes of a retail theft analysis."""

    NO_THEFT = "NO_THEFT"
    THEFT = "THEFT"
    INCONCLUSIVE = "INCONCLUSIVE"

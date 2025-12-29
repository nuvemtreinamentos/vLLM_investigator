from __future__ import annotations

from abc import ABC, abstractmethod

from domain.entities import Case


class CaseQueryRepository(ABC):
    """Port for listing/searching cases for review UIs."""

    @abstractmethod
    def list_recent(self, limit: int = 50) -> list[Case]:
        raise NotImplementedError

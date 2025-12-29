from __future__ import annotations

from abc import ABC, abstractmethod

from domain.schemas import DecisionRecord


class DecisionQueryRepository(ABC):
    """Port for reading decisions and review artifacts."""

    @abstractmethod
    def get_by_case_id(self, case_id: str) -> DecisionRecord | None:
        raise NotImplementedError

    @abstractmethod
    def list_recent(self, limit: int = 50) -> list[DecisionRecord]:
        raise NotImplementedError

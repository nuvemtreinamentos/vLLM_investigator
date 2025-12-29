from __future__ import annotations

from abc import ABC, abstractmethod

from domain.entities import Transaction


class TransactionRepository(ABC):
    """Port for loading case transactions."""

    @abstractmethod
    def list_by_case_id(self, case_id: str) -> list[Transaction]:
        raise NotImplementedError

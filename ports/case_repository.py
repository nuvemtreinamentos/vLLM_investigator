from __future__ import annotations

from abc import ABC, abstractmethod

from domain.entities import Case


class CaseRepository(ABC):
    """Port for loading case metadata."""

    @abstractmethod
    def get_by_id(self, case_id: str) -> Case:
        raise NotImplementedError

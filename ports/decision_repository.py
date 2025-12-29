from __future__ import annotations

from abc import ABC, abstractmethod

from domain.schemas import AnalysisResult


class DecisionRepository(ABC):
    """Port for persisting analysis results."""

    @abstractmethod
    def upsert(self, case_id: str, result: AnalysisResult) -> None:
        raise NotImplementedError

from __future__ import annotations

from abc import ABC, abstractmethod

from domain.entities import Transaction
from domain.schemas import AnalysisResult


class LLMAnalyzer(ABC):
    """Port for an LLM-based analysis component.

    Future replacement options:
    - vLLM (OpenAI-compatible)
    - JSON-only output with strict schema validation
    - temperature=0
    """

    @abstractmethod
    def analyze(self, image_description: str, transactions: list[Transaction]) -> AnalysisResult:
        raise NotImplementedError

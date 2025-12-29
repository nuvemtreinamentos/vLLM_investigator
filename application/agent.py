from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from application.graph import build_graph
from ports.case_repository import CaseRepository
from ports.decision_repository import DecisionRepository
from ports.image_loader import ImageLoader
from ports.llm_analyzer import LLMAnalyzer
from ports.transaction_repository import TransactionRepository


@dataclass(frozen=True, slots=True)
class RetailTheftAgent:
    """Application service that owns orchestration.

    This is the primary entrypoint for callers (HTTP/Kafka/CLI in the future).

    Future integration point:
    - A message broker (Kafka/RabbitMQ) can trigger `run(case_id)`.
    """

    case_repository: CaseRepository
    transaction_repository: TransactionRepository
    image_loader: ImageLoader
    llm_analyzer: LLMAnalyzer
    decision_repository: DecisionRepository

    def build(self) -> Any:
        return build_graph(
            case_repository=self.case_repository,
            transaction_repository=self.transaction_repository,
            image_loader=self.image_loader,
            llm_analyzer=self.llm_analyzer,
            decision_repository=self.decision_repository,
        )

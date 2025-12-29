from __future__ import annotations

from typing import NotRequired, TypedDict

from domain.entities import Case, Transaction
from domain.schemas import AnalysisResult


class AgentState(TypedDict):
    """State passed through the LangGraph pipeline."""

    case_id: str
    case: NotRequired[Case]
    image_description: NotRequired[str]
    transactions: NotRequired[list[Transaction]]
    analysis_result: NotRequired[AnalysisResult]

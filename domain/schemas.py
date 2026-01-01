from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from domain.decisions import Decision


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    """Result from analyzing an image + transactions."""

    decision: Decision
    confidence: float
    reasoning: str
    decided_at: datetime

    # Optional artifacts for analyst review / debugging.
    model: str | None = None
    prompt: str | None = None
    raw_model_output: str | None = None
    image_description: str | None = None
    transactions_json: str | None = None
    inference_time_seconds: float | None = None


@dataclass(frozen=True, slots=True)
class DecisionRecord:
    """Decision persisted for a case (including optional review artifacts)."""

    case_id: str
    result: AnalysisResult

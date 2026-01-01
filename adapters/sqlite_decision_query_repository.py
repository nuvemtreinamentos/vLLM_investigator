from __future__ import annotations

import sqlite3
from datetime import datetime

from domain.decisions import Decision
from domain.schemas import AnalysisResult, DecisionRecord
from ports.decision_query_repository import DecisionQueryRepository


class SqliteDecisionQueryRepository(DecisionQueryRepository):
    """SQLite adapter for reading decisions + review artifacts."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def get_by_case_id(self, case_id: str) -> DecisionRecord | None:
        with sqlite3.connect(self._db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT case_id, decision, confidence, reasoning, decided_at,
                       model, prompt, raw_model_output, image_description, transactions_json, inference_time_seconds
                FROM decisions
                WHERE case_id = ?
                """,
                (case_id,),
            ).fetchone()

        if row is None:
            return None

        return _row_to_record(row)

    def list_recent(self, limit: int = 50) -> list[DecisionRecord]:
        with sqlite3.connect(self._db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT case_id, decision, confidence, reasoning, decided_at,
                       model, prompt, raw_model_output, image_description, transactions_json, inference_time_seconds
                FROM decisions
                ORDER BY decided_at DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()

        return [_row_to_record(r) for r in rows]


def _row_to_record(row: sqlite3.Row) -> DecisionRecord:
    decided_at = _parse_timestamp(row["decided_at"])

    result = AnalysisResult(
        decision=Decision(str(row["decision"])),
        confidence=float(row["confidence"]),
        reasoning=str(row["reasoning"]),
        decided_at=decided_at,
        model=_none_if_empty(row["model"]),
        prompt=_none_if_empty(row["prompt"]),
        raw_model_output=_none_if_empty(row["raw_model_output"]),
        image_description=_none_if_empty(row["image_description"]),
        transactions_json=_none_if_empty(row["transactions_json"]),
        inference_time_seconds=_parse_float_or_none(row["inference_time_seconds"]),
    )

    return DecisionRecord(case_id=str(row["case_id"]), result=result)


def _parse_timestamp(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    raise TypeError(f"Unsupported timestamp type: {type(value)}")


def _parse_float_or_none(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        return float(value) if value.strip() else None
    return None


def _none_if_empty(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return str(value)

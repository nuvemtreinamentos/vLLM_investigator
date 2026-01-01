from __future__ import annotations

import sqlite3

from domain.schemas import AnalysisResult
from ports.decision_repository import DecisionRepository


class SqliteDecisionRepository(DecisionRepository):
    """SQLite adapter for persisting decisions.

    We keep this adapter intentionally simple: it receives a fully-formed
    `AnalysisResult` and writes it to the `decisions` table.

    Future replacement:
    - Replace SQLite with PostgreSQL (same port, new adapter).
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def upsert(self, case_id: str, result: AnalysisResult) -> None:
        with sqlite3.connect(self._db_path) as conn:
            conn.execute(
                """
                INSERT INTO decisions(
                    case_id,
                    decision,
                    confidence,
                    reasoning,
                    decided_at,
                    model,
                    prompt,
                    raw_model_output,
                    image_description,
                    transactions_json,
                    inference_time_seconds
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(case_id)
                DO UPDATE SET
                    decision = excluded.decision,
                    confidence = excluded.confidence,
                    reasoning = excluded.reasoning,
                    decided_at = excluded.decided_at,
                    model = excluded.model,
                    prompt = excluded.prompt,
                    raw_model_output = excluded.raw_model_output,
                    image_description = excluded.image_description,
                    transactions_json = excluded.transactions_json,
                    inference_time_seconds = excluded.inference_time_seconds
                """,
                (
                    case_id,
                    result.decision.value,
                    float(result.confidence),
                    str(result.reasoning),
                    result.decided_at.isoformat(),
                    getattr(result, "model", None),
                    getattr(result, "prompt", None),
                    getattr(result, "raw_model_output", None),
                    getattr(result, "image_description", None),
                    getattr(result, "transactions_json", None),
                    getattr(result, "inference_time_seconds", None),
                ),
            )
            conn.commit()

from __future__ import annotations

import sqlite3
from datetime import datetime

from domain.entities import Case
from ports.case_query_repository import CaseQueryRepository


class SqliteCaseQueryRepository(CaseQueryRepository):
    """SQLite adapter for listing cases."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def list_recent(self, limit: int = 50) -> list[Case]:
        with sqlite3.connect(self._db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT id, image_path, status, created_at
                FROM cases
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()

        return [
            Case(
                id=str(r["id"]),
                image_path=str(r["image_path"]),
                status=str(r["status"]),
                created_at=_parse_timestamp(r["created_at"]),
            )
            for r in rows
        ]


def _parse_timestamp(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    raise TypeError(f"Unsupported timestamp type: {type(value)}")

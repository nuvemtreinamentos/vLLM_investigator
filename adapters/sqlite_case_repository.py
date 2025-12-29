from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import datetime

from domain.entities import Case
from ports.case_repository import CaseRepository


class SqliteCaseRepository(CaseRepository):
    """SQLite adapter for the `cases` table."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def get_by_id(self, case_id: str) -> Case:
        with sqlite3.connect(self._db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT id, image_path, status, created_at FROM cases WHERE id = ?",
                (case_id,),
            ).fetchone()

        if row is None:
            raise KeyError(f"Case not found: {case_id}")

        created_at = _parse_timestamp(row["created_at"])
        return Case(
            id=str(row["id"]),
            image_path=str(row["image_path"]),
            status=str(row["status"]),
            created_at=created_at,
        )


def _parse_timestamp(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        # We store ISO 8601 strings.
        return datetime.fromisoformat(value)
    raise TypeError(f"Unsupported timestamp type: {type(value)}")

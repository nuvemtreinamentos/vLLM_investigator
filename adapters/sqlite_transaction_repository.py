from __future__ import annotations

import sqlite3
from datetime import datetime

from domain.entities import Transaction
from ports.transaction_repository import TransactionRepository


class SqliteTransactionRepository(TransactionRepository):
    """SQLite adapter for the `transactions` table."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def list_by_case_id(self, case_id: str) -> list[Transaction]:
        with sqlite3.connect(self._db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """
                SELECT id, case_id, product_name, quantity, price, occurred_at
                FROM transactions
                WHERE case_id = ?
                ORDER BY occurred_at ASC, id ASC
                """,
                (case_id,),
            ).fetchall()

        return [
            Transaction(
                id=int(r["id"]),
                case_id=str(r["case_id"]),
                product_name=str(r["product_name"]),
                quantity=int(r["quantity"]),
                price=float(r["price"]),
                occurred_at=_parse_timestamp(r["occurred_at"]),
            )
            for r in rows
        ]


def _parse_timestamp(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    raise TypeError(f"Unsupported timestamp type: {type(value)}")

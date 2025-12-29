from __future__ import annotations

import os
import random
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True, slots=True)
class SeedConfig:
    """Configuration for seeding the local SQLite database."""

    db_path: Path
    images_dir: Path
    num_cases: int = 25


def seed_database(config: SeedConfig) -> None:
    """Creates schema and populates fake cases, transactions, and placeholder images."""

    config.images_dir.mkdir(parents=True, exist_ok=True)
    config.db_path.parent.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(str(config.db_path)) as conn:
        _create_schema(conn)
        _migrate_schema(conn)

        if not _has_cases(conn):
            _insert_fake_data(conn, config)

        # Ensure older seeded DBs get transaction timestamps.
        _backfill_transaction_timestamps(conn)

        # Normalize seed transactions so every case has exactly:
        # - Coca-Cola at 18:05:20
        # - SOLD at 18:05:30
        _normalize_seed_transactions(conn)
        conn.commit()


def _create_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cases (
            id TEXT PRIMARY KEY,
            image_path TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TIMESTAMP NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            case_id TEXT NOT NULL,
            product_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            price REAL NOT NULL,
            occurred_at TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS decisions (
            case_id TEXT PRIMARY KEY,
            decision TEXT NOT NULL,
            confidence REAL NOT NULL,
            reasoning TEXT NOT NULL,
            decided_at TIMESTAMP NOT NULL,

            -- Optional artifacts for analyst review.
            model TEXT,
            prompt TEXT,
            raw_model_output TEXT,
            image_description TEXT,
            transactions_json TEXT
        )
        """
    )


def _has_cases(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT COUNT(1) FROM cases").fetchone()
    return int(row[0]) > 0


def _insert_fake_data(conn: sqlite3.Connection, config: SeedConfig) -> None:
    rng = random.Random(1337)

    statuses = ["NEW", "OPEN", "READY_FOR_REVIEW"]

    now = datetime.now(timezone.utc)

    for i in range(config.num_cases):
        case_id = f"CASE_{i+1:03d}"

        # Required path format: images/case_<id>.jpg
        image_rel_path = f"images/case_{case_id}.jpg"
        _write_placeholder_jpeg(config.images_dir / f"case_{case_id}.jpg")

        conn.execute(
            "INSERT INTO cases(id, image_path, status, created_at) VALUES (?, ?, ?, ?)",
            (case_id, image_rel_path, rng.choice(statuses), now.isoformat()),
        )

        # Create a plausible timeline for this case.
        # Seed timeline is intentionally fixed for downstream evaluation.
        case_start = now.replace(microsecond=0)

        coca_occurred_at = case_start.replace(hour=18, minute=5, second=20, microsecond=0)
        sold_occurred_at = case_start.replace(hour=18, minute=5, second=30, microsecond=0)

        coca_price = 2.29
        coca_qty = 1
        basket_total = round(coca_price * coca_qty, 2)

        conn.execute(
            """
            INSERT INTO transactions(case_id, product_name, quantity, price, occurred_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (case_id, "Coca-Cola", coca_qty, coca_price, coca_occurred_at.isoformat()),
        )
        conn.execute(
            """
            INSERT INTO transactions(case_id, product_name, quantity, price, occurred_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (case_id, "SOLD", 1, basket_total, sold_occurred_at.isoformat()),
        )


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Applies small, safe schema migrations for the local SQLite DB."""

    # Add `occurred_at` column to transactions if it doesn't exist.
    columns = [row[1] for row in conn.execute("PRAGMA table_info(transactions)").fetchall()]
    if "occurred_at" not in columns:
        conn.execute("ALTER TABLE transactions ADD COLUMN occurred_at TIMESTAMP")

    # Add optional review artifact columns to decisions if they don't exist.
    decision_columns = [row[1] for row in conn.execute("PRAGMA table_info(decisions)").fetchall()]
    for col in [
        "model",
        "prompt",
        "raw_model_output",
        "image_description",
        "transactions_json",
    ]:
        if col not in decision_columns:
            conn.execute(f"ALTER TABLE decisions ADD COLUMN {col} TEXT")


def _backfill_transaction_timestamps(conn: sqlite3.Connection) -> None:
    """Backfills missing transaction timestamps for older seeded DBs."""

    # If occurred_at is NULL, set it to the case created_at.
    conn.execute(
        """
        UPDATE transactions
        SET occurred_at = (
            SELECT created_at FROM cases WHERE cases.id = transactions.case_id
        )
        WHERE occurred_at IS NULL
        """
    )


def _normalize_seed_transactions(conn: sqlite3.Connection) -> None:
    """Ensures each case has exactly two transactions (Coca-Cola + SOLD) at fixed times."""

    cases = conn.execute("SELECT id, created_at FROM cases").fetchall()
    for case_id, created_at in cases:
        created_dt = datetime.fromisoformat(created_at)
        coca_dt = created_dt.replace(hour=18, minute=5, second=20, microsecond=0)
        sold_dt = created_dt.replace(hour=18, minute=5, second=30, microsecond=0)

        coca_price = 2.29
        coca_qty = 1
        basket_total = round(coca_price * coca_qty, 2)

        conn.execute("DELETE FROM transactions WHERE case_id = ?", (case_id,))
        conn.execute(
            """
            INSERT INTO transactions(case_id, product_name, quantity, price, occurred_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (case_id, "Coca-Cola", coca_qty, coca_price, coca_dt.isoformat()),
        )
        conn.execute(
            """
            INSERT INTO transactions(case_id, product_name, quantity, price, occurred_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (case_id, "SOLD", 1, basket_total, sold_dt.isoformat()),
        )


def _seconds(value: int):
    # Kept as a helper to avoid importing timedelta at module top.
    from datetime import timedelta

    return timedelta(seconds=value)


def _write_placeholder_jpeg(path: Path) -> None:
    """Writes a tiny valid-ish JPEG header so file isn't empty.

    The agent does not decode images yet; this is just a placeholder artifact.
    """

    if path.exists():
        return

    path.parent.mkdir(parents=True, exist_ok=True)

    # Minimal JPEG SOI + EOI markers.
    # This is enough for most tools to recognize it as a jpeg file.
    data = bytes([0xFF, 0xD8, 0xFF, 0xD9])
    path.write_bytes(data)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    cfg = SeedConfig(db_path=root / "data" / "fake_db.sqlite", images_dir=root / "images")
    seed_database(cfg)
    print(f"Seeded: {cfg.db_path}")

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class SeedConfig:
    """Configuration for seeding the local SQLite database."""

    db_path: Path
    images_dir: Path
    seed_path: Path | None = None
    reset_db: bool = True
    default_status: str = "READY_FOR_REVIEW"


def seed_database(config: SeedConfig) -> None:
    """Seeds the local SQLite database from `scripts/seeddb.json`.

    This seeder is intentionally simple and deterministic:
    - It reads the seed file.
    - It creates schema if needed.
    - By default it clears existing cases/transactions/decisions and re-inserts.
    """

    config.db_path.parent.mkdir(parents=True, exist_ok=True)

    seed_path = config.seed_path or (Path(__file__).resolve().parent / "seeddb.json")
    cases = _load_seed_cases(seed_path)

    with sqlite3.connect(str(config.db_path)) as conn:
        _create_schema(conn)
        _migrate_schema(conn)

        if config.reset_db:
            _reset_tables(conn)

        _insert_seed_cases(conn, cases, config)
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
            transactions_json TEXT,
            inference_time_seconds REAL
        )
        """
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
        "inference_time_seconds",
    ]:
        if col not in decision_columns:
            conn.execute(f"ALTER TABLE decisions ADD COLUMN {col} TEXT")
def _reset_tables(conn: sqlite3.Connection) -> None:
    # Wipe all data so the DB always matches the seed file.
    conn.execute("DELETE FROM decisions")
    conn.execute("DELETE FROM transactions")
    conn.execute("DELETE FROM cases")

    # Reset autoincrement counters.
    conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('transactions')")


def _load_seed_cases(seed_path: Path) -> list[dict[str, Any]]:
    if not seed_path.exists():
        raise FileNotFoundError(f"Seed file not found: {seed_path}")

    raw = seed_path.read_text(encoding="utf-8")
    data = _parse_relaxed_seed_text(raw)

    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        raise TypeError("Seed file must contain a list of cases")

    cases: list[dict[str, Any]] = []
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            raise TypeError(f"Case #{i+1} must be an object")
        cases.append(item)
    return cases


def _parse_relaxed_seed_text(text: str) -> Any:
    """Parses the user's relaxed 'json' format.

    Supports:
    - Unquoted keys: case: "1"
    - JS-style comments: // ... and /* ... */
    - key=value pairs inside objects: type="item_scanned"
    - Multiple top-level objects separated by commas (we wrap into a list)
    """

    text = text.lstrip("\ufeff").strip()

    # Strip comments first.
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//.*?$", "", text, flags=re.MULTILINE)

    # Wrap multiple top-level objects into a JSON array if needed.
    first = next((c for c in text if not c.isspace()), "")
    if first != "[":
        text = "[" + text + "]"

    # Convert key=value to key: value
    text = re.sub(r"(\b[A-Za-z_][A-Za-z0-9_]*\b)\s*=", r"\1:", text)

    # Quote unquoted keys so we can use the stdlib json module.
    text = re.sub(
        r"(?P<prefix>[{,]\s*)(?P<key>[A-Za-z_][A-Za-z0-9_]*)\s*:",
        r'\g<prefix>"\g<key>":',
        text,
    )

    # Remove trailing commas (JSON doesn't allow them).
    text = re.sub(r",\s*(?=[}\]])", "", text)

    # If braces/brackets are unbalanced (common when commenting out chunks),
    # attempt to auto-close them.
    text = _auto_close_brackets(text)

    return json.loads(text)


def _auto_close_brackets(text: str) -> str:
    stack: list[str] = []
    in_string = False
    escape = False

    for ch in text:
        if in_string:
            if escape:
                escape = False
                continue
            if ch == "\\":
                escape = True
                continue
            if ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
            continue
        if ch == "{" or ch == "[":
            stack.append(ch)
            continue
        if ch == "}" and stack and stack[-1] == "{":
            stack.pop()
            continue
        if ch == "]" and stack and stack[-1] == "[":
            stack.pop()
            continue

    if not stack:
        return text

    closing = []
    for opener in reversed(stack):
        closing.append("}" if opener == "{" else "]")
    return text + "".join(closing)


def _insert_seed_cases(conn: sqlite3.Connection, cases: list[dict[str, Any]], config: SeedConfig) -> None:
    now = datetime.now(timezone.utc)

    for case in cases:
        case_raw = case.get("case") or case.get("case_id") or case.get("id")
        if case_raw is None:
            raise ValueError("Each case must have a 'case' field")

        case_id = _normalize_case_id(str(case_raw))
        status = str(case.get("status") or config.default_status)

        txs = case.get("transactions")
        if not isinstance(txs, list) or not txs:
            raise ValueError(f"Case {case_id} must have a non-empty 'transactions' list")

        # Determine created_at from earliest transaction timestamp.
        occurred_at_list: list[datetime] = []
        for tx in txs:
            if not isinstance(tx, dict):
                raise TypeError(f"Case {case_id}: each transaction must be an object")
            ts = tx.get("timestamp")
            if ts is None:
                raise ValueError(f"Case {case_id}: transaction missing 'timestamp'")
            occurred_at_list.append(_parse_timestamp(str(ts)))
        created_at = min(occurred_at_list) if occurred_at_list else now

        image_rel_path = str(case.get("image_path") or f"images/case_{case_id}.png")

        conn.execute(
            "INSERT OR REPLACE INTO cases(id, image_path, status, created_at) VALUES (?, ?, ?, ?)",
            (case_id, image_rel_path, status, created_at.isoformat()),
        )

        # Replace the case's transactions with the seed data.
        conn.execute("DELETE FROM transactions WHERE case_id = ?", (case_id,))

        for tx in txs:
            tx_type = str(tx.get("type") or "").strip()
            occurred_at = _parse_timestamp(str(tx.get("timestamp")))

            if tx_type == "item_scanned":
                item_description = tx.get("item_description")
                if item_description is None:
                    raise ValueError(f"Case {case_id}: item_scanned requires 'item_description'")
                price = _parse_money(tx.get("price"))
                product_name = str(item_description)
                quantity = int(tx.get("quantity") or 1)
                conn.execute(
                    """
                    INSERT INTO transactions(case_id, product_name, quantity, price, occurred_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (case_id, product_name, quantity, price, occurred_at.isoformat()),
                )
            elif tx_type == "order_fulfilled":
                total = _parse_money(tx.get("total"))
                conn.execute(
                    """
                    INSERT INTO transactions(case_id, product_name, quantity, price, occurred_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (case_id, "SOLD", 1, total, occurred_at.isoformat()),
                )
            elif tx_type == "order_cancelled":
                total = _parse_money(tx.get("total"))
                conn.execute(
                    """
                    INSERT INTO transactions(case_id, product_name, quantity, price, occurred_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (case_id, "CANCELLED", 1, -total, occurred_at.isoformat()),
                )
            elif tx_type == "cancellation":
                # A per-item cancellation event (user removed an item or aborted checkout).
                item_description = tx.get("item_description")
                if item_description is None:
                    raise ValueError(f"Case {case_id}: cancellation requires 'item_description'")
                price = _parse_money(tx.get("price"))
                # Record as a negative-priced transaction to reflect reversal.
                product_name = str(item_description)
                quantity = 1
                conn.execute(
                    """
                    INSERT INTO transactions(case_id, product_name, quantity, price, occurred_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (case_id, product_name, quantity, -price, occurred_at.isoformat()),
                )
            else:
                raise ValueError(f"Case {case_id}: unsupported transaction type: {tx_type!r}")


def _normalize_case_id(value: str) -> str:
    v = value.strip()
    if v.upper().startswith("CASE_"):
        return v.upper()
    if v.isdigit():
        return f"CASE_{int(v):03d}"
    # Fall back to a safe-ish identifier.
    return v


def _parse_timestamp(value: str) -> datetime:
    v = value.strip()
    if v.endswith("Z"):
        v = v[:-1] + "+00:00"
    dt = datetime.fromisoformat(v)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _parse_money(value: Any) -> float:
    if value is None:
        raise ValueError("Missing required money value")
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    # Normalize common currency formats like "$1,234.56" or "(1.23)" to negatives.
    # Remove currency symbols and thousands separators.
    s = s.replace("$", "")
    s = s.replace(",", "")
    # Support accounting negatives like (1.23)
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    # Strip any stray whitespace or currency codes
    s = s.strip()
    return float(s)


def _seconds(value: int):
    # Kept as a helper to avoid importing timedelta at module top.
    from datetime import timedelta

    return timedelta(seconds=value)




if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    cfg = SeedConfig(
        db_path=root / "data" / "fake_db.sqlite",
        images_dir=root / "images",
        seed_path=root / "scripts" / "seeddb.json",
        reset_db=True,
    )
    seed_database(cfg)
    print(f"Seeded: {cfg.db_path}")

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from domain.decisions import Decision
from domain.entities import Transaction
from domain.schemas import AnalysisResult
from ports.llm_analyzer import LLMAnalyzer


class MockLLMAnalyzer(LLMAnalyzer):
    """Deterministic mock "LLM" analyzer.

    Design goals:
    - No network calls.
    - Deterministic output for the same inputs.
    - Encodes a few simple, explainable heuristics.

    Future replacement:
    - Replace this adapter with a vLLM/OpenAI-compatible client (temperature=0)
      returning JSON-only output validated into `AnalysisResult`.
    """

    # Keep "magic" numbers centralized.
    HIGH_VALUE_TOTAL_USD: float = 300.0
    HIGH_RISK_PRODUCT_KEYWORDS: tuple[str, ...] = (
        "gift card",
        "razor",
        "perfume",
        "cosmetic",
        "baby formula",
        "electronics",
    )

    def analyze(self, image_path: str, transactions: list[Transaction]) -> AnalysisResult:
        # For mock, we'll simulate image description based on path
        image_description = f"Mock description for {image_path}"
        total_value = sum(t.quantity * t.price for t in transactions)
        contains_high_risk = any(
            any(k in t.product_name.lower() for k in self.HIGH_RISK_PRODUCT_KEYWORDS)
            for t in transactions
        )
        concealment_signal = "conceal" in image_description.lower() or "concealing" in image_description.lower()

        # Explainable rule-based decisions.
        if concealment_signal and (contains_high_risk or total_value >= self.HIGH_VALUE_TOTAL_USD):
            return AnalysisResult(
                decision=Decision.THEFT,
                confidence=0.82,
                reasoning=(
                    "Image suggests concealment and transactions show high-risk/high-value items. "
                    f"total_value=${total_value:.2f}"
                ),
                decided_at=_now_utc(),
                model="mock",
                image_description=image_description,
                transactions_json=_transactions_to_json(transactions),
            )

        if not concealment_signal and total_value < (self.HIGH_VALUE_TOTAL_USD / 4):
            return AnalysisResult(
                decision=Decision.NO_THEFT,
                confidence=0.78,
                reasoning=f"Low total value and no concealment signal. total_value=${total_value:.2f}",
                decided_at=_now_utc(),
                model="mock",
                image_description=image_description,
                transactions_json=_transactions_to_json(transactions),
            )

        # For the rest, deterministically choose between INCONCLUSIVE/NO_THEFT/THEFT.
        # This simulates an LLM that sometimes cannot be sure.
        bucket = _stable_bucket(image_description, transactions)
        if bucket == 0:
            decision = Decision.INCONCLUSIVE
            confidence = 0.55
            reasoning = "Signals are mixed; analyst review recommended."
        elif bucket == 1:
            decision = Decision.NO_THEFT
            confidence = 0.62
            reasoning = "Transactions are plausible; no strong visual indicators of theft."
        else:
            decision = Decision.THEFT
            confidence = 0.64
            reasoning = "Behavioral and transaction patterns are mildly suspicious."

        return AnalysisResult(
            decision=decision,
            confidence=confidence,
            reasoning=f"{reasoning} total_value=${total_value:.2f}",
            decided_at=_now_utc(),
            model="mock",
            image_description=image_description,
            transactions_json=_transactions_to_json(transactions),
        )


def _transactions_to_json(transactions: list[Transaction]) -> str:
    items = [
        {
            "id": t.id,
            "case_id": t.case_id,
            "occurred_at": t.occurred_at.isoformat(),
            "product_name": t.product_name,
            "quantity": t.quantity,
            "price": t.price,
        }
        for t in transactions
    ]
    return json.dumps(items, ensure_ascii=False)


def _stable_bucket(image_description: str, transactions: list[Transaction]) -> int:
    h = hashlib.sha256()
    h.update(image_description.encode("utf-8"))
    for t in transactions:
        h.update(f"|{t.product_name}:{t.quantity}:{t.price}".encode("utf-8"))
    # 0..2
    return h.digest()[0] % 3


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)

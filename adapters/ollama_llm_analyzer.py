from __future__ import annotations

import base64
import json
import logging
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from domain.decisions import Decision
from domain.entities import Transaction
from domain.schemas import AnalysisResult
from ports.llm_analyzer import LLMAnalyzer


@dataclass(frozen=True, slots=True)
class OllamaConfig:
    """Configuration for a local Ollama server."""

    base_url: str = "http://localhost:11434"
    # Use a fast text-only model for reasoning (qwen3-vl models are slow for text-only tasks).
    # For vision analysis, qwen3-vl:4b is used in the ImageLoader.
    model: str = "qwen3-vl:4b"
    timeout_seconds: float = 120.0


class OllamaLLMAnalyzer(LLMAnalyzer):
    """LLMAnalyzer implemented via local Ollama.

    This adapter asks the model for strict JSON so the application can remain
    deterministic and testable.

    Note: this uses the image *description* produced by the ImageLoader.
    If you want the LLM to see pixels directly for the decision step, we can
    extend the port to pass raw bytes (but that’s a design change).
    """

    def __init__(self, *, config: OllamaConfig | None = None) -> None:
        self._config = config or OllamaConfig()

    def analyze(self, image_path: str, transactions: list[Transaction]) -> AnalysisResult:
        # Load and encode the image
        path = Path(__file__).resolve().parent.parent / image_path  # relative to project root

        if not path.exists():
            image_b64 = ""  # or handle error
        else:
            image_b64 = base64.b64encode(path.read_bytes()).decode("ascii")

        prompt = _build_prompt(transactions=transactions)

        print(f"Full prompt: {prompt}")

        response_text = _ollama_generate(
            base_url=self._config.base_url,
            model=self._config.model,
            prompt=prompt,
            images=[image_b64] if image_b64 else [],
            timeout_seconds=self._config.timeout_seconds,
        )

        decision, confidence, reasoning = _parse_analysis_json(response_text)

        return AnalysisResult(
            decision=decision,
            confidence=confidence,
            reasoning=reasoning,
            decided_at=_now_utc(),
            model=self._config.model,
            prompt=prompt,
            raw_model_output=response_text,
            image_description=image_path,  # or empty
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


def _build_prompt(*, transactions: list[Transaction]) -> str:
    lines: list[str] = []
    lines.append("You are a retail loss-prevention analyst.")
    lines.append("You will receive: (1) an image, (2) POS transactions.")
    lines.append(
        "Transaction timestamps are critical: they represent what the payment gateway recorded at each moment. "
        "Use them to reason about whether a sale occurred at the time the person was at the store."
    )
    lines.append("Your job: decide whether theft occurred.")
    lines.append("Return ONLY valid JSON, no markdown, no commentary.")
    lines.append("Schema:")
    lines.append(
        '{"decision":"NO_THEFT|THEFT|INCONCLUSIVE","confidence":0.0,"reasoning":"..."}'
    )
    lines.append("Rules:")
    lines.append("- confidence must be a float between 0 and 1")
    lines.append("- reasoning must be a short single paragraph")
    lines.append("- if evidence is insufficient, choose INCONCLUSIVE")
    lines.append("")
    lines.append("TRANSACTIONS:")
    if not transactions:
        lines.append("(none)")
    else:
        for t in transactions:
            lines.append(
                f"- occurred_at={t.occurred_at.isoformat()}, product={t.product_name!r}, qty={t.quantity}, price={t.price}"
            )

    return "\n".join(lines)


def _ollama_generate(*, base_url: str, model: str, prompt: str, images: list[str] = [], timeout_seconds: float) -> str:
    url = f"{base_url.rstrip('/')}/api/generate"

    payload = {
        "model": model,
        "prompt": prompt,
        "images": images,
        "stream": False,
        # Prefer JSON mode when supported (Ollama supports `format: "json"` for many models).
        "format": "json",
        "options": {"temperature": 0},
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.URLError as e:
        raise RuntimeError(
            "Failed to call local Ollama server. "
            "Ensure Ollama is running and the model is pulled. "
            f"url={url} model={model} error={e}"
        ) from e

    data = json.loads(body)
    if "response" not in data and "thinking" not in data:
        raise RuntimeError(f"Unexpected Ollama response shape: keys={list(data.keys())}")

    # qwen3-vl:4b + `format: json` returns the JSON in `thinking` and an empty `response`.
    response = str(data.get("response") or "").strip()
    if response:
        return response

    thinking = str(data.get("thinking") or "").strip()
    if thinking:
        return thinking

    raise RuntimeError("Ollama returned empty response and thinking")


_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


def _parse_analysis_json(text: str) -> tuple[Decision, float, str]:
    raw = text.strip()

    # Some models may still wrap JSON in extra text; extract the first object.
    match = _JSON_OBJECT_RE.search(raw)
    if match is None:
        raise ValueError(f"Model did not return JSON. Raw response: {raw[:400]}")

    obj = json.loads(match.group(0))

    decision_str = str(obj.get("decision", "")).strip().upper()
    if decision_str not in {d.value for d in Decision}:
        raise ValueError(f"Invalid decision: {decision_str!r}")

    confidence = float(obj.get("confidence"))
    confidence = max(0.0, min(1.0, confidence))

    reasoning = str(obj.get("reasoning", "")).strip()
    if not reasoning:
        raise ValueError("Missing reasoning")

    return Decision(decision_str), confidence, reasoning


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from io import BytesIO

from openai import OpenAI
from PIL import Image

from domain.decisions import Decision
from domain.entities import Transaction
from domain.schemas import AnalysisResult
from ports.llm_analyzer import LLMAnalyzer


@dataclass(frozen=True, slots=True)
class VLLMConfig:
    base_url: str = "http://localhost:8000/v1"
    api_key: str = "token"
    model: str = "Qwen/Qwen3-VL-4B-Instruct"
    timeout_seconds: float = 120.0


class VLLMLLMAnalyzer(LLMAnalyzer):
    """LLMAnalyzer implemented via vLLM OpenAI-compatible API server."""

    def __init__(self, *, config: VLLMConfig | None = None) -> None:
        self._config = config or VLLMConfig()
        self._client = OpenAI(base_url=self._config.base_url, api_key=self._config.api_key)

    def analyze(self, image_path: str, transactions: list[Transaction]) -> AnalysisResult:
        # Resolve image path relative to project root
        project_root = Path(__file__).resolve().parent.parent
        path = project_root / image_path

        enable_vision = os.environ.get("INVESTIGATOR_ENABLE_VISION", "1").strip().lower() in {"1", "true", "yes"}
        image_url_obj = None
        if enable_vision:
            if path.exists():
                image_url_obj = _load_image_data_url(path)
                print(f"[VLLM Analyzer] Vision enabled; attaching image: {path.name}")
            else:
                # Vision requested but image missing; proceed without image
                print(f"[VLLM Analyzer] Vision enabled but image not found: {path}")
        else:
            # Vision disabled; proceed without image
            print("[VLLM Analyzer] Vision disabled; sending text-only prompt.")

        # Compute prompt budget to avoid exceeding server max_model_len
        server_max_len = int(os.environ.get("INVESTIGATOR_SERVER_MAX_MODEL_LEN", "1536"))
        image_token_budget = int(os.environ.get("INVESTIGATOR_IMAGE_TOKEN_BUDGET", "600"))
        reserve_margin = int(os.environ.get("INVESTIGATOR_PROMPT_MARGIN_TOKENS", "128"))

        # If an image is attached, reserve tokens for it; otherwise, no reservation
        reserved = image_token_budget if image_url_obj else 0
        allowed_text_tokens = max(256, server_max_len - reserved - reserve_margin)

        prompt = _build_prompt(transactions=transactions, max_text_tokens=allowed_text_tokens)

        # Build multi-modal chat content
        # Place the image first (when present), then the text prompt
        content: list[dict[str, Any]] = []
        if image_url_obj:
            content.append(image_url_obj)
            print(f"[VLLM Analyzer] Included image in request: {path.name}")
        else:
            if enable_vision:
                print("[VLLM Analyzer] Vision enabled but no image content attached.")
            else:
                print("[VLLM Analyzer] Vision disabled; sending text-only prompt.")
        content.append({"type": "text", "text": prompt})

        max_output_tokens = int(os.environ.get("INVESTIGATOR_MAX_OUTPUT_TOKENS", "512"))

        resp = self._client.chat.completions.create(
            model=self._config.model,
            messages=[{"role": "user", "content": content}],
            temperature=0,
            max_tokens=max_output_tokens,
            timeout=self._config.timeout_seconds,
        )

        response_text = (resp.choices[0].message.content or "").strip()
        decision, confidence, reasoning = _parse_analysis_json(response_text)

        return AnalysisResult(
            decision=decision,
            confidence=confidence,
            reasoning=reasoning,
            decided_at=_now_utc(),
            model=self._config.model,
            prompt=prompt,
            raw_model_output=response_text,
            image_description=image_path,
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


def _load_image_data_url(path: Path) -> dict[str, Any] | None:
    """Load and downscale the image, returning an image_url content block.

    Downscales to `INVESTIGATOR_MAX_IMAGE_SIZE` (longest edge) to reduce token usage.
    """

    # Configure maximum dimension; default 800px.
    max_dim = int(os.environ.get("INVESTIGATOR_MAX_IMAGE_SIZE", "800"))

    try:
        with Image.open(path) as img:
            img = img.convert("RGB")
            img.thumbnail((max_dim, max_dim))
            buf = BytesIO()
            img.save(buf, format="JPEG", quality=85, optimize=True)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            return {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
    except Exception as exc:  # Fallback to raw bytes if Pillow fails
        print(f"[VLLM Analyzer] Failed to downscale image ({exc}); sending original bytes")
        suffix = path.suffix.lower().lstrip(".")
        mime = "image/jpeg" if suffix in {"jpg", "jpeg"} else ("image/png" if suffix == "png" else "image/jpeg")
        b64 = base64.b64encode(path.read_bytes()).decode("ascii")
        return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}


def _build_prompt(*, transactions: list[Transaction], max_text_tokens: int) -> str:
    lines: list[str] = []
    lines.append("You are a retail loss-prevention analyst.")
    lines.append("You will receive: (1) an image, (2) POS transactions. Always use the image for visual evidence.")
    lines.append(
        "Transaction timestamps are critical: they represent what the payment gateway recorded at each moment. "
        "Use them to reason about whether a sale occurred at the time the person was at the store."
    )
    lines.append("Your job: decide whether theft occurred.")
    lines.append("Return ONLY valid JSON, no markdown, no commentary.")
    lines.append("Schema:")
    lines.append('{"decision":"NO_THEFT|THEFT|INCONCLUSIVE","confidence":0.0,"reasoning":"..."}')
    lines.append("Rules:")
    lines.append("- confidence must be a float between 0.05 and 0.95 (avoid 0.0/1.0)")
    lines.append("- reasoning must be a short single paragraph and must reference both the image and the transactions")
    lines.append("- if image and transactions clearly align to a valid sale, choose NO_THEFT with confidence 0.7-0.95")
    lines.append("- if image shows product taken without matching sale, choose THEFT with confidence 0.6-0.9")
    lines.append("- if evidence is insufficient, choose INCONCLUSIVE, with confidence 0.2-0.6")
    lines.append("")
    lines.append("TRANSACTIONS:")
    if not transactions:
        lines.append("(none)")
    else:
        # Add transactions until we reach the token budget
        header_text = "\n".join(lines)
        used = _approx_token_count(header_text)
        for t in transactions:
            entry = (
                f"- occurred_at={t.occurred_at.isoformat()}, product={t.product_name!r}, qty={t.quantity}, price={t.price}"
            )
            projected = used + _approx_token_count("\n" + entry)
            if projected > max_text_tokens:
                lines.append("(additional transactions omitted due to context limits)")
                break
            lines.append(entry)
            used = projected

    return "\n".join(lines)


_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


def _parse_analysis_json(text: str) -> tuple[Decision, float, str]:
    raw = text.strip()

    match = _JSON_OBJECT_RE.search(raw)
    if match is None:
        raise ValueError(f"Model did not return JSON. Raw response: {raw[:400]}")

    obj = json.loads(match.group(0))

    decision_str = str(obj.get("decision", "")).strip().upper()
    if decision_str not in {d.value for d in Decision}:
        raise ValueError(f"Invalid decision: {decision_str!r}")

    confidence = float(obj.get("confidence"))
    confidence = max(0.05, min(0.95, confidence))

    reasoning = str(obj.get("reasoning", "")).strip()
    if not reasoning:
        raise ValueError("Missing reasoning")

    return Decision(decision_str), confidence, reasoning


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _approx_token_count(text: str) -> int:
    """
    Rough character-to-token estimator.
    Assumes ~4 characters per token on average; provides a conservative upper bound.
    """
    return max(1, (len(text) // 4))
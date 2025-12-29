from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from ports.image_loader import ImageLoader


@dataclass(frozen=True, slots=True)
class OllamaConfig:
    """Configuration for a local Ollama server."""

    base_url: str = "http://localhost:11434"
    model: str = "qwen3-vl:4b"
    timeout_seconds: float = 120.0


class OllamaQwenVLImageLoader(ImageLoader):
    """Generates an image description using qwen3-vl running in Ollama.

    This adapter is still local-only (no cloud dependency) and keeps the
    integration behind the `ImageLoader` port.

    Future replacement:
    - Local images -> S3 (different ImageLoader adapter)
    - Ollama -> vLLM/OpenAI-compatible vision model (different adapter)
    """

    def __init__(self, *, base_dir: str | Path, config: OllamaConfig | None = None) -> None:
        self._base_dir = Path(base_dir)
        self._config = config or OllamaConfig()

    def describe(self, image_path: str) -> str:
        path = Path(image_path)
        if not path.is_absolute():
            path = self._base_dir / path

        if not path.exists():
            return f"IMAGE_MISSING: {path.as_posix()}"

        image_b64 = base64.b64encode(path.read_bytes()).decode("ascii")

        prompt = (
            "You are analyzing a retail store scene image for loss-prevention. "
            "Describe what you see, focusing on potentially relevant theft cues. "
            "Be concise. Output plain text with 3-6 short bullet lines using '-' prefix. "
            "Do not use markdown headings."
        )

        response_text = _ollama_generate(
            base_url=self._config.base_url,
            model=self._config.model,
            prompt=prompt,
            images=[image_b64],
            timeout_seconds=self._config.timeout_seconds,
        )

        return response_text.strip()


def _ollama_generate(
    *,
    base_url: str,
    model: str,
    prompt: str,
    images: list[str],
    timeout_seconds: float,
) -> str:
    url = f"{base_url.rstrip('/')}/api/generate"
    payload = {
        "model": model,
        "prompt": prompt,
        "images": images,
        "stream": False,
        # Keep deterministic behavior for production-readiness.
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
    if "response" not in data:
        raise RuntimeError(f"Unexpected Ollama response shape: keys={list(data.keys())}")

    return str(data["response"])

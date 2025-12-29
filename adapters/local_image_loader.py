from __future__ import annotations

import re
from pathlib import Path

from ports.image_loader import ImageLoader


class LocalImageLoader(ImageLoader):
    """Loads an image from the local filesystem and returns a description.

    This is intentionally *not* a vision model yet; it provides a stable seam
    for future integrations.

    Future replacement:
    - Replace local paths with S3 keys + signed URL fetching.
    - Replace heuristics with a vision model or OCR.
    """

    def __init__(self, base_dir: str | Path) -> None:
        self._base_dir = Path(base_dir)

    def describe(self, image_path: str) -> str:
        path = Path(image_path)
        if not path.is_absolute():
            path = self._base_dir / path

        if not path.exists():
            return f"IMAGE_MISSING: {path.as_posix()}"

        size_bytes = path.stat().st_size
        filename = path.name.lower()

        # Deterministic placeholder "visual" signal.
        # (In real life: vision/OCR model output.)
        if size_bytes == 0:
            return f"PLACEHOLDER_IMAGE_EMPTY_FILE: {filename}"

        # Use the case number embedded in the filename (e.g., case_case_001.jpg)
        # to simulate different scenes without encoding extra meaning in the path.
        # This keeps the database image_path format stable.
        case_number = _extract_case_number(filename)
        if case_number is not None and (case_number % 9 == 0 or case_number % 13 == 0):
            return f"PERSON_POSSIBLY_CONCEALING_ITEM: {filename}"

        return f"STORE_SCENE_GENERIC: {filename}; size_bytes={size_bytes}"


_CASE_NUMBER_RE = re.compile(r"case_(?:case_)?(\d+)")


def _extract_case_number(filename: str) -> int | None:
    match = _CASE_NUMBER_RE.search(filename)
    if match is None:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None

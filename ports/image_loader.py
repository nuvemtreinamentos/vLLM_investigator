from __future__ import annotations

from abc import ABC, abstractmethod


class ImageLoader(ABC):
    """Port for loading and summarizing an image for downstream reasoning.

    In the future this can be replaced with a vision model or OCR pipeline.
    """

    @abstractmethod
    def describe(self, image_path: str) -> str:
        raise NotImplementedError

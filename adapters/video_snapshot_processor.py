from __future__ import annotations

import math
import os
from typing import List

from moviepy import VideoFileClip
from PIL import Image


class VideoSnapshotProcessor:
    """Processes a video into periodic snapshots and merges them into a grid.

    - Captures one snapshot every `interval_seconds`.
    - Merges all snapshots into a single image with `columns` columns.
    """

    def video_to_snapshot_grid(
        self,
        video_path: str,
        output_image_path: str,
        interval_seconds: int = 2,
        columns: int = 6,
    ) -> str:
        """Generate a snapshot grid image from a video.

        Args:
            video_path: Path to the input video file.
            output_image_path: Path for the resulting grid image (e.g., .jpg or .png).
            interval_seconds: Interval between snapshots in seconds (default: 2).
            columns: Number of columns in the final grid (default: 6).

        Returns:
            The path to the saved grid image.
        """

        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be greater than 0")
        if columns <= 0:
            raise ValueError("columns must be greater than 0")

        # Ensure output directory exists
        os.makedirs(os.path.dirname(output_image_path), exist_ok=True)

        # Disable audio to avoid codec issues when only reading frames
        clip = VideoFileClip(video_path, audio=False)
        duration = int(clip.duration)

        # Collect frame times at the specified interval
        frame_times: List[int] = list(range(0, duration, interval_seconds))
        if not frame_times:
            raise ValueError("No frames to capture from the provided video.")

        frames: List[Image.Image] = []
        for t in frame_times:
            frame = clip.get_frame(t)  # numpy array (H, W, C)
            frames.append(Image.fromarray(frame))

        # Determine grid size
        total = len(frames)
        cols = columns
        rows = math.ceil(total / cols)

        # Assume all frames are the same size
        w, h = frames[0].size

        # Create blank canvas for the grid
        grid_img = Image.new("RGB", (cols * w, rows * h))

        # Paste frames sequentially into the grid
        for i, frame in enumerate(frames):
            x = (i % cols) * w
            y = (i // cols) * h
            grid_img.paste(frame, (x, y))

        # Save and return path
        grid_img.save(output_image_path)
        return output_image_path

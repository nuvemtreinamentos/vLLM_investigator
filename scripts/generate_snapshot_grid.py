import os
import sys
import time
from pathlib import Path

# Ensure project root is on sys.path for imports
workspace_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(workspace_root))

from adapters.video_snapshot_processor import VideoSnapshotProcessor


def main():
    # workspace_root already computed above
    images_dir = workspace_root / "images"
    video_file = images_dir / "Fdy0GscpQsafbJy1DpeT8A.mp4"
    output_dir = images_dir / "consolidated_snapshots"
    output_dir.mkdir(parents=True, exist_ok=True)

    # Output file name
    output_image = output_dir / "snapshot_grid.png"

    log_path = output_dir / "snapshot_log.txt"
    output_dir.mkdir(parents=True, exist_ok=True)
    with open(log_path, "w", encoding="utf-8") as log:
        def log_print(*args):
            print(*args)
            print(*args, file=log)

        log_print(f"Video file exists: {video_file.exists()} at {video_file}")
        log_print(f"Output dir exists: {output_dir.exists()} at {output_dir}")

        processor = VideoSnapshotProcessor()
        try:
            start = time.perf_counter()
            result_path = processor.video_to_snapshot_grid(
                video_path=str(video_file),
                output_image_path=str(output_image),
                interval_seconds=2,
                columns=6,
            )
            elapsed = time.perf_counter() - start
            log_print(f"Saved snapshot grid to {result_path}")
            log_print(f"Snapshot generation took {elapsed:.2f} seconds")
        except Exception as e:
            # Print detailed error info
            import traceback
            log_print("Snapshot generation failed:")
            log_print(f"Type: {type(e).__name__}")
            log_print(f"Message: {e}")
            traceback.print_exc()
            # Also write traceback to the log file explicitly
            traceback.print_exc(file=log)


if __name__ == "__main__":
    main()

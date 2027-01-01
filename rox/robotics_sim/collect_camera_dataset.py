"""Capture real frames from a running ROX Godot simulation for detector training.

This tool records images and camera metadata only. It does not fabricate labels.
Annotate the saved images with a real annotation tool before detector training.
"""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path
import time

import cv2
import numpy as np

from .client import SimulationClient

CAMERAS = ("top", "middle", "lower")


def capture_dataset(client, output: Path, count: int, interval: float,
                    episode_id: str, cameras: tuple[str, ...]) -> int:
    if count < 1:
        raise ValueError("count must be at least 1")
    if interval < 0:
        raise ValueError("interval cannot be negative")
    if not episode_id.strip():
        raise ValueError("episode_id cannot be empty")
    if not cameras or any(camera not in CAMERAS for camera in cameras):
        raise ValueError("cameras must contain valid ROX camera names")
    output.mkdir(parents=True, exist_ok=True)
    metadata_path = output / "frames.jsonl"
    saved = 0
    with metadata_path.open("a", encoding="utf-8") as metadata:
        for index in range(count):
            for camera in cameras:
                frame = client.request("frame", camera=camera)
                if frame.get("camera") != camera:
                    raise ValueError(f"Camera identity mismatch for {camera}.")
                encoded = frame.get("png")
                if not isinstance(encoded, str):
                    raise ValueError(f"Camera {camera} returned no PNG payload.")
                try:
                    png = base64.b64decode(encoded, validate=True)
                except Exception as exc:
                    raise ValueError(f"Camera {camera} returned invalid base64.") from exc
                image = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
                if image is None:
                    raise ValueError(f"Camera {camera} returned invalid PNG data.")
                height, width = image.shape[:2]
                if width != int(frame["width"]) or height != int(frame["height"]):
                    raise ValueError(f"Camera {camera} image dimensions do not match metadata.")
                filename = f"{episode_id}_{index:06d}_{camera}.png"
                path = output / filename
                if path.exists():
                    raise FileExistsError(f"Refusing to overwrite existing frame: {path}")
                path.write_bytes(png)
                record = {
                    "image": filename,
                    "episode_id": episode_id,
                    "frame_index": index,
                    "camera": camera,
                    "width": width,
                    "height": height,
                    "origin_chassis_m": frame.get("origin"),
                    "basis": frame.get("basis"),
                    "fov_deg": frame.get("fov"),
                    "sim_timestamp_ms": frame.get("timestamp_ms"),
                    "captured_unix_s": time.time(),
                    "annotation_status": "unlabelled",
                }
                metadata.write(json.dumps(record, allow_nan=False) + "\n")
                metadata.flush()
                saved += 1
            if interval:
                time.sleep(interval)
    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--port", type=int, default=5128)
    parser.add_argument("--frames", type=int, default=100)
    parser.add_argument("--interval", type=float, default=0.2)
    parser.add_argument("--episode-id", required=True,
                        help="Unique scene/episode identifier; do not reuse it.")
    parser.add_argument("--camera", choices=(*CAMERAS, "all"), default="all")
    args = parser.parse_args()
    cameras = CAMERAS if args.camera == "all" else (args.camera,)
    with SimulationClient(args.port) as client:
        saved = capture_dataset(client, args.output, args.frames, args.interval,
                                args.episode_id, cameras)
    print(f"Captured {saved} real camera frames. Images remain unlabelled.")


if __name__ == "__main__":
    main()

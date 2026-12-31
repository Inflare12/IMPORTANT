from __future__ import annotations

"""Generate a local YOLO dataset from the ROX Godot training camera.

Simulator ground truth is used ONLY to write training labels. The saved images
are real viewport captures; inference never receives the target coordinates.
"""
import argparse
import random
import socket
import time
from pathlib import Path

import yaml

from rox.robotics.godot_env import GodotReachEnv


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot", required=True, help="Path to the Godot GUI executable (not the headless binary).")
    parser.add_argument("--output", type=Path, default=Path(".rox/datasets/rox_target"))
    parser.add_argument("--samples", type=int, default=240)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--settle", type=float, default=0.12, help="Seconds to allow the camera to render after reset.")
    args = parser.parse_args()
    if args.samples < 20 or args.samples > 5000:
        parser.error("--samples must be between 20 and 5000.")
    if args.settle < 0 or args.settle > 2:
        parser.error("--settle must be between 0 and 2 seconds.")

    root = args.output.expanduser().resolve()
    for split in ("train", "val"):
        (root / "images" / split).mkdir(parents=True, exist_ok=True)
        (root / "labels" / split).mkdir(parents=True, exist_ok=True)

    env = GodotReachEnv(
        Path(__file__).resolve().parents[1] / "Training",
        godot_binary=str(Path(args.godot).expanduser().resolve()),
        port=free_port(),
        render_mode="human",
    )
    written = {"train": 0, "val": 0}
    positives = {"train": 0, "val": 0}
    rng = random.Random(args.seed)
    try:
        for index in range(args.samples):
            seed = rng.randrange(1, 2**31 - 1)
            env.reset(seed=seed)
            if args.settle:
                time.sleep(args.settle)
            image = env.capture_frame()
            probe = env.capture_spatial_probe()
            width = int.from_bytes(image[16:20], "big")
            height = int.from_bytes(image[20:24], "big")
            split = "val" if index % 5 == 0 else "train"
            label_line = ""
            if probe.get("available") and probe.get("in_viewport", False):
                pw, ph = (int(v) for v in probe["image_size"])
                if (pw, ph) != (width, height):
                    raise RuntimeError(f"Camera/probe size mismatch: image={width}x{height}, probe={pw}x{ph}.")
                cx, cy = (float(v) for v in probe["pixel_center"])
                depth = float(probe["depth_m"])
                intrinsics = probe["intrinsics"]
                # The target collider is a 9 cm radius sphere. This calibrated
                # projection creates a bounding-box label, not an inference input.
                bw = 2.0 * float(intrinsics["fx"]) * 0.09 / depth
                bh = 2.0 * float(intrinsics["fy"]) * 0.09 / depth
                x1, y1 = max(0.0, cx - bw / 2), max(0.0, cy - bh / 2)
                x2, y2 = min(float(width), cx + bw / 2), min(float(height), cy + bh / 2)
                if x2 > x1 and y2 > y1:
                    label_line = (
                        f"0 {(x1 + x2) / (2 * width):.6f} "
                        f"{(y1 + y2) / (2 * height):.6f} "
                        f"{(x2 - x1) / width:.6f} {(y2 - y1) / height:.6f}\n"
                    )
            stem = f"rox_{index:05d}"
            (root / "images" / split / f"{stem}.png").write_bytes(image)
            (root / "labels" / split / f"{stem}.txt").write_text(label_line, encoding="utf-8")
            written[split] += 1
            positives[split] += bool(label_line)
            if (index + 1) % 20 == 0 or index + 1 == args.samples:
                print(f"[DATA] {index + 1}/{args.samples} frames; positives={sum(positives.values())}")
    finally:
        env.close()

    config = {
        "path": ".",
        "train": "images/train",
        "val": "images/val",
        "nc": 1,
        "names": ["training_target"],
    }
    config_path = root / "dataset.yaml"
    config_path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    print(f"[DONE] Dataset: {config_path}")
    print(f"[DONE] Images: {written}; labelled positives: {positives}")
    if min(positives.values()) < 5:
        raise SystemExit("Not enough positive labels in both splits. Inspect camera framing and increase --samples.")


if __name__ == "__main__":
    main()

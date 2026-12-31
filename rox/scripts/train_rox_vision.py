#!/usr/bin/env python
"""Train and validate a ROX YOLO detector using only local assets."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import tempfile

import yaml

from rox.robotics.vision_training import validate_detection_dataset


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Train ROX object detection from a local dataset and local YOLO checkpoint."
    )
    parser.add_argument("--weights", required=True, help="Existing local .pt checkpoint; downloads are disabled.")
    parser.add_argument("--data", required=True, help="Local YOLO dataset YAML.")
    parser.add_argument("--output", required=True, help="Output project directory.")
    parser.add_argument("--name", default="rox-vision", help="Run name inside the output directory.")
    parser.add_argument("--epochs", type=int, default=100)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--device", default="cpu", help="cpu, 0, 0,1, etc.; defaults to CPU.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    weights = Path(args.weights).expanduser().resolve()
    output = Path(args.output).expanduser().resolve()
    if not weights.is_file() or weights.suffix.lower() != ".pt":
        raise SystemExit(f"Local YOLO .pt weights file is required; no download will be attempted: {weights}")
    if args.epochs <= 0 or args.imgsz <= 0 or args.imgsz % 32 or args.batch <= 0 or args.workers < 0:
        raise SystemExit("epochs, batch and image size must be positive; imgsz must be divisible by 32; workers cannot be negative.")
    if not args.name or Path(args.name).name != args.name or args.name in {".", ".."}:
        raise SystemExit("--name must be a simple directory name.")
    if output == weights.parent or output == Path(weights.anchor):
        raise SystemExit("Choose a separate output directory; do not overwrite the model checkpoint directory.")

    dataset = validate_detection_dataset(args.data)
    output.mkdir(parents=True, exist_ok=True)
    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise SystemExit("Install the optional vision extra: pip install -e '.[vision]'") from exc

    # Write a sanitized local config with no download hook. All train/val
    # paths were checked before Ultralytics receives this file.
    with tempfile.TemporaryDirectory(prefix="rox-vision-") as temporary:
        sanitized_yaml = Path(temporary) / "dataset.yaml"
        sanitized_yaml.write_text(
            yaml.safe_dump(dataset, sort_keys=False),
            encoding="utf-8",
        )
        print("Training uses local data and weights only. Ultralytics AGPL-3.0 licensing applies.")
        model = YOLO(str(weights))
        model.train(
            data=str(sanitized_yaml),
            epochs=args.epochs,
            imgsz=args.imgsz,
            batch=args.batch,
            workers=args.workers,
            device=args.device,
            project=str(output),
            name=args.name,
            exist_ok=False,
        )
        best = output / args.name / "weights" / "best.pt"
        if not best.is_file():
            raise RuntimeError(f"Training finished without a best checkpoint: {best}")
        validation = YOLO(str(best)).val(data=str(sanitized_yaml), plots=False, device=args.device)
        print(f"Best checkpoint: {best}")
        metrics = getattr(validation, "results_dict", {})
        if isinstance(metrics, dict):
            for key, value in sorted(metrics.items()):
                if isinstance(value, (int, float)):
                    print(f"{key}: {value:.5f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

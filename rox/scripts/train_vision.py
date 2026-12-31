from __future__ import annotations

"""Train the ROX object detector from a validated, local YOLO dataset."""
import argparse
from pathlib import Path

import yaml

from rox.robotics.vision_training import validate_detection_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(".rox/datasets/rox_target/dataset.yaml"))
    parser.add_argument("--weights", type=Path, required=True, help="Existing local YOLO .pt weights; no automatic download.")
    parser.add_argument("--minutes", type=float, default=10.0)
    parser.add_argument("--imgsz", type=int, default=416)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--device", default="auto", help="auto, cpu, or a CUDA device index such as 0.")
    parser.add_argument("--project", type=Path, default=Path(".rox/runs/vision"))
    parser.add_argument("--name", default="rox_target")
    args = parser.parse_args()
    weights = args.weights.expanduser().resolve()
    if not weights.is_file():
        parser.error(f"Local base weights not found: {weights}")
    if not 0.1 <= args.minutes <= 120:
        parser.error("--minutes must be between 0.1 and 120.")
    if args.imgsz < 128 or args.imgsz > 1280 or args.imgsz % 32:
        parser.error("--imgsz must be 128..1280 and divisible by 32.")
    if args.batch < 1 or args.batch > 128:
        parser.error("--batch must be between 1 and 128.")

    config = validate_detection_dataset(args.data)
    # Write a sanitized config so a dataset-supplied download hook is never run.
    safe_yaml = args.data.expanduser().resolve().with_name(args.data.stem + ".local.yaml")
    safe_yaml.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")

    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise SystemExit("Install ROX vision dependencies first: pip install -e '.[vision]'") from exc

    model = YOLO(str(weights))
    device = args.device
    if device == "auto":
        try:
            import torch
            device = "0" if torch.cuda.is_available() else "cpu"
        except ImportError:
            device = "cpu"
    print(f"[TRAIN] device={device}; time_limit={args.minutes:g} minutes; data={safe_yaml}")
    result = model.train(
        data=str(safe_yaml),
        time=args.minutes * 60.0,
        imgsz=args.imgsz,
        batch=args.batch,
        device=device,
        workers=0,
        project=str(args.project.expanduser().resolve()),
        name=args.name,
        exist_ok=True,
        plots=True,
        patience=20,
        seed=2026,
        deterministic=True,
        verbose=True,
    )
    save_dir = Path(getattr(getattr(model, "trainer", None), "save_dir", args.project / args.name))
    best = save_dir / "weights" / "best.pt"
    if not best.is_file():
        raise SystemExit(f"Training ended but best.pt was not produced. Inspect run directory: {save_dir}")
    print(f"[DONE] Trained detector: {best.resolve()}")
    print("[NOTE] This trains object detection, not the PPO control policy. Visual-policy training remains a separate integration/evaluation stage.")


if __name__ == "__main__":
    main()

"""Local-only dataset validation and YOLO training helpers."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def validate_detection_dataset(data_yaml: str | Path) -> dict[str, Any]:
    """Load a YOLO dataset config and validate all declared local splits.

    Dataset auto-download hooks are deliberately discarded. Training must use
    files already present on disk; no URL or download directive is followed.
    """
    source = Path(data_yaml).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Dataset YAML does not exist: {source}")
    try:
        config = yaml.safe_load(source.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"Could not read dataset YAML: {exc}") from exc
    if not isinstance(config, dict):
        raise ValueError("Dataset YAML root must be a mapping.")

    root_value = config.get("path", source.parent)
    if not isinstance(root_value, (str, Path)):
        raise ValueError("Dataset root path must be a string.")
    root = Path(root_value).expanduser()
    if not root.is_absolute():
        root = (source.parent / root).resolve()
    else:
        root = root.resolve()

    for split in ("train", "val"):
        if split not in config:
            raise ValueError(f"Dataset YAML must define '{split}'.")
        entries = config[split]
        if isinstance(entries, str):
            entries = [entries]
        if not isinstance(entries, list) or not entries or not all(isinstance(item, str) and item.strip() for item in entries):
            raise ValueError(f"Dataset '{split}' must be a path or non-empty list of paths.")
        for entry in entries:
            candidate = Path(entry).expanduser()
            if not candidate.is_absolute():
                candidate = root / candidate
            candidate = candidate.resolve()
            if any(char in str(candidate) for char in ("*", "?", "[")):
                if not list(candidate.parent.glob(candidate.name)):
                    raise FileNotFoundError(f"Dataset {split} path pattern has no local matches: {entry}")
            elif not candidate.exists():
                raise FileNotFoundError(f"Dataset {split} path does not exist: {candidate}")

    names = config.get("names")
    if isinstance(names, dict):
        try:
            indices = sorted(int(key) for key in names)
        except (TypeError, ValueError) as exc:
            raise ValueError("Dataset class-name keys must be integer indices.") from exc
        if indices != list(range(len(indices))):
            raise ValueError("Dataset class-name indices must be contiguous from zero.")
        class_count = len(names)
    elif isinstance(names, list) and all(isinstance(name, str) and name.strip() for name in names):
        class_count = len(names)
    else:
        raise ValueError("Dataset YAML must define class names as a list or indexed mapping.")
    if class_count <= 0:
        raise ValueError("Dataset must define at least one class.")
    declared_count = config.get("nc", class_count)
    if isinstance(declared_count, bool) or not isinstance(declared_count, int) or declared_count != class_count:
        raise ValueError("Dataset 'nc' must match the number of class names.")

    sanitized = dict(config)
    sanitized["path"] = str(root)
    sanitized.pop("download", None)
    return sanitized

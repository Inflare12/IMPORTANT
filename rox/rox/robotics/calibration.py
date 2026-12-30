from __future__ import annotations

import json
import os
import tempfile
from math import isfinite
from pathlib import Path
from typing import Any


class CalibrationStore:
    """Versioned, atomic calibration persistence; never moves hardware during load."""

    SCHEMA_VERSION = 1

    def __init__(self, path: Path) -> None:
        self.path = Path(path).expanduser().resolve()

    def save(self, joints: dict[str, dict[str, float]]) -> None:
        if not isinstance(joints, dict) or not joints:
            raise ValueError("At least one joint calibration is required.")
        normalized: dict[str, dict[str, float]] = {}
        for name, values in joints.items():
            if not name or not isinstance(values, dict):
                raise ValueError("Invalid joint calibration entry.")
            required = {"zero", "scale", "minimum", "maximum"}
            if set(values) != required:
                raise ValueError(f"Calibration for {name} must contain {sorted(required)}.")
            try:
                row = {key: float(values[key]) for key in required}
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Calibration for {name} must contain numeric values.") from exc
            if not all(isfinite(value) for value in row.values()):
                raise ValueError(f"Calibration for {name} contains non-finite values.")
            if row["scale"] == 0 or row["minimum"] >= row["maximum"]:
                raise ValueError(f"Calibration for {name} has invalid scale or range.")
            normalized[name] = row

        payload = {"schema_version": self.SCHEMA_VERSION, "joints": normalized}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.path.parent, delete=False) as handle:
                temp_name = handle.name
                json.dump(payload, handle, indent=2, sort_keys=True, allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        finally:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)

    def load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        if payload.get("schema_version") != self.SCHEMA_VERSION:
            raise ValueError("Unsupported calibration schema version.")
        joints = payload.get("joints")
        if not isinstance(joints, dict):
            raise ValueError("Calibration file is malformed.")
        return joints

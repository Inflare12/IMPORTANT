"""Validated access to ROX simulator scene metadata.

The data returned here is explicitly simulator ground truth. It is not a camera
perception result and must not be used as evidence of vision-model performance.
"""
from __future__ import annotations

import math
from typing import Any, Callable


class GodotSceneTools:
    """Read-only high-level scene observation adapter over the Godot bridge."""

    def __init__(self, request: Callable[[str, dict[str, Any] | None], dict[str, Any]]) -> None:
        self._request = request

    def observe_scene(self) -> dict[str, Any]:
        payload = self._request("scene.observe", {})
        if not isinstance(payload, dict):
            raise RuntimeError("Godot scene observation must be an object.")
        if payload.get("available") is not True:
            raise RuntimeError(str(payload.get("reason", "Godot scene observation is unavailable.")))
        if payload.get("source") != "godot_simulator_ground_truth":
            raise RuntimeError("Godot scene observation has an unrecognized provenance.")
        objects = payload.get("objects")
        if not isinstance(objects, list):
            raise RuntimeError("Godot scene observation has no object list.")
        for item in objects:
            if not isinstance(item, dict):
                raise RuntimeError("Godot scene object entries must be objects.")
            if not isinstance(item.get("id"), str) or not item["id"]:
                raise RuntimeError("Godot scene object is missing a stable ID.")
            if not isinstance(item.get("label"), str) or not item["label"]:
                raise RuntimeError("Godot scene object is missing a label.")
            position = item.get("position_world_m")
            if (
                not isinstance(position, list)
                or len(position) != 3
                or any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in position)
            ):
                raise RuntimeError("Godot scene object has an invalid world position.")
        return payload

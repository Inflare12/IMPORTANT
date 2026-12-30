"""Simulator-state checks for commanded ROX motion."""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence


def motion_confirmed(
    before: Mapping[str, object],
    after: Mapping[str, object],
    action: Sequence[float],
    *,
    tolerance: float = 1e-5,
) -> bool:
    """Return whether the state changed along the single commanded action axis.

    Action layout: base x, base z, base yaw, turret, then 14 arm joints.
    Missing, malformed, multi-axis, and zero actions fail closed.
    """
    if tolerance < 0 or not math.isfinite(tolerance):
        raise ValueError("tolerance must be a finite non-negative number")
    if len(action) != 18:
        return False
    try:
        values = [float(value) for value in action]
    except (TypeError, ValueError, OverflowError):
        return False
    if not all(math.isfinite(value) for value in values):
        return False
    active = [index for index, value in enumerate(values) if value != 0.0]
    if len(active) != 1:
        return False
    index = active[0]
    try:
        if index in (0, 1):
            old = before["base_position"]
            new = after["base_position"]
            if not isinstance(old, Sequence) or not isinstance(new, Sequence):
                return False
            if len(old) != 3 or len(new) != 3:
                return False
            axis = 0 if index == 0 else 2
            delta = float(new[axis]) - float(old[axis])
        elif index == 2:
            old_yaw = float(before["base_yaw"])
            new_yaw = float(after["base_yaw"])
            delta = math.atan2(math.sin(new_yaw - old_yaw), math.cos(new_yaw - old_yaw))
        else:
            old = before["joint_angles"]
            new = after["joint_angles"]
            joint_index = index - 3
            if not isinstance(old, Sequence) or not isinstance(new, Sequence):
                return False
            if len(old) <= joint_index or len(new) <= joint_index:
                return False
            delta = float(new[joint_index]) - float(old[joint_index])
        return math.isfinite(delta) and abs(delta) > tolerance
    except (KeyError, TypeError, ValueError, OverflowError):
        return False

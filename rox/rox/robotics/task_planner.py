"""Deterministic, safety-bounded natural-language command parser for ROX.

This module translates a small, explicit command grammar into normalized
18-axis actions. It never invents unsupported manipulation capabilities.
"""
from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class MotionStep:
    phrase: str
    action: tuple[float, ...]
    seconds: float


@dataclass(frozen=True)
class ParsedTask:
    steps: tuple[MotionStep, ...]


_DIRECTIONS = {
    # Godot base axes are world X (action 0) and world Z (action 1).
    # At zero yaw, the robot faces -Z and its left side is -X.
    "move forward": (0.0, -1.0, 0.0),
    "go forward": (0.0, -1.0, 0.0),
    "go straight": (0.0, -1.0, 0.0),
    "move ahead": (0.0, -1.0, 0.0),
    "move backward": (0.0, 1.0, 0.0),
    "go backward": (0.0, 1.0, 0.0),
    "move back": (0.0, 1.0, 0.0),
    "go back": (0.0, 1.0, 0.0),
    "reverse": (0.0, 1.0, 0.0),
    "move left": (-1.0, 0.0, 0.0),
    "go left": (-1.0, 0.0, 0.0),
    "move right": (1.0, 0.0, 0.0),
    "go right": (1.0, 0.0, 0.0),
    "turn left": (0.0, 0.0, 1.0),
    "rotate left": (0.0, 0.0, 1.0),
    "turn right": (0.0, 0.0, -1.0),
    "rotate right": (0.0, 0.0, -1.0),
}

# Action layout: base[0:3], turret[3], left arm[4:9],
# right arm[9:14], floor arm[14:18].
_ARM_SHOULDER = {"left": 5, "right": 10, "floor": 15}
_ARM_ELBOW = {"left": 6, "right": 11, "floor": 16}

_FILLER_PREFIXES = ("please ", "rox ", "hey rox ", "can you ", "could you ")
_FILLER_SUFFIXES = (" please", " rox")


def _duration(text: str) -> tuple[str, float]:
    match = re.search(r"\s+(?:for\s+)?(\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds)\s*$", text)
    if not match:
        return text.strip(), 0.5
    return text[:match.start()].strip(), min(3.0, max(0.1, float(match.group(1))))


def _canonicalize(text: str) -> str:
    phrase = " ".join(text.lower().strip().split())
    for prefix in _FILLER_PREFIXES:
        if phrase.startswith(prefix):
            phrase = phrase[len(prefix):].strip()
            break
    for suffix in _FILLER_SUFFIXES:
        if phrase.endswith(suffix):
            phrase = phrase[:-len(suffix)].strip()
            break

    # Common spoken variants are converted to one unambiguous command form.
    phrase = re.sub(r"^(?:lift|raise) the (left|right|floor) arm$", r"raise \1 arm", phrase)
    phrase = re.sub(r"^(?:drop|lower) the (left|right|floor) arm$", r"lower \1 arm", phrase)
    phrase = re.sub(r"^move the (left|right|floor) arm up$", r"raise \1 arm", phrase)
    phrase = re.sub(r"^move the (left|right|floor) arm down$", r"lower \1 arm", phrase)
    phrase = re.sub(r"^move the (left|right|floor) arm out$", r"extend \1 arm", phrase)
    phrase = re.sub(r"^move the (left|right|floor) arm in$", r"retract \1 arm", phrase)
    phrase = re.sub(r"^(?:spin|rotate) the (?:upper body|top) (left|right)$", r"rotate turret \1", phrase)
    return phrase


def parse_task(text: str) -> ParsedTask | None:
    """Parse one or more safe, bounded movement/arm commands; return None if unknown."""
    normalized = " ".join(text.lower().strip().split())
    if not normalized:
        return None
    parts = re.split(r"\s+(?:and then|then|and)\s+", normalized)
    if not 1 <= len(parts) <= 6:
        return None

    steps: list[MotionStep] = []
    for raw in parts:
        phrase, seconds = _duration(raw)
        phrase = _canonicalize(phrase)
        action = [0.0] * 18

        direction = _DIRECTIONS.get(phrase)
        if direction is not None:
            action[0:3] = direction
            steps.append(MotionStep(phrase, tuple(action), seconds))
            continue

        arm_match = re.fullmatch(
            r"(raise|lower|extend|retract) (left|right|floor)(?: arm)?", phrase
        )
        if arm_match:
            operation, arm = arm_match.groups()
            index = _ARM_SHOULDER[arm] if operation in {"raise", "lower"} else _ARM_ELBOW[arm]
            action[index] = 0.65 if operation in {"raise", "extend"} else -0.65
            steps.append(MotionStep(phrase, tuple(action), seconds))
            continue

        turret_match = re.fullmatch(r"(?:rotate|turn) (?:the )?(?:upper module|turret) (left|right)", phrase)
        if turret_match:
            side = turret_match.group(1)
            action[3] = -0.65 if side == "left" else 0.65
            steps.append(MotionStep(phrase, tuple(action), seconds))
            continue

        return None

    return ParsedTask(tuple(steps))

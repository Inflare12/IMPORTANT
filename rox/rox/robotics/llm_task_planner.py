"""LLM-backed natural-language task planner for ROX.

The model interprets the user's goal; a strict validator converts only supported
primitive actions into the simulator's existing 18-axis control interface.
The LLM never supplies raw actuator values.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request

from rox.robotics.task_planner import MotionStep, ParsedTask

_ACTIONS: dict[str, tuple[int, float]] = {
    "move_forward": (1, -1.0),
    "move_backward": (1, 1.0),
    "move_left": (0, -1.0),
    "move_right": (0, 1.0),
    "turn_left": (2, 1.0),
    "turn_right": (2, -1.0),
    "rotate_turret_left": (3, -0.65),
    "rotate_turret_right": (3, 0.65),
    "raise_left_arm": (5, 0.65),
    "lower_left_arm": (5, -0.65),
    "extend_left_arm": (6, 0.65),
    "retract_left_arm": (6, -0.65),
    "raise_right_arm": (10, 0.65),
    "lower_right_arm": (10, -0.65),
    "extend_right_arm": (11, 0.65),
    "retract_right_arm": (11, -0.65),
    "raise_floor_arm": (15, 0.65),
    "lower_floor_arm": (15, -0.65),
    "extend_floor_arm": (16, 0.65),
    "retract_floor_arm": (16, -0.65),
}

_SYSTEM_PROMPT = """You are the task interpreter for ROX, a simulated mobile manipulator.
Interpret the user's natural-language request and return ONLY JSON:
{"steps":[{"action":"move_forward","seconds":0.5}]}
Allowed actions: """ + ", ".join(_ACTIONS) + """.
Rules:
- Use only the allowed actions. Never invent an action.
- Return 1 to 6 ordered steps for a supported movement request.
- Each step duration must be between 0.1 and 3.0 seconds.
- If the user asks for grasping, picking up, carrying, delivery, navigation to a named place,
  object search, or any capability not represented by the allowed actions, return {"steps":[]}.
- Do not turn questions or conversation into movement.
- Resolve ordinary paraphrases and multi-part instructions by meaning, not exact phrase matching.
- Speech recognition may mishear the wake name ROX as a similar short word; treat a likely wake-name prefix as addressing ROX, not as the requested action.
- No markdown, prose, actuator numbers, or additional keys.
"""


def wait_for_ollama(base_url: str, *, timeout_s: float = 15.0) -> bool:
    """Wait for the local Ollama HTTP API instead of guessing its startup time."""
    deadline = time.monotonic() + max(0.0, timeout_s)
    endpoint = base_url.rstrip("/") + "/api/tags"
    while True:
        try:
            request = urllib.request.Request(endpoint, method="GET")
            with urllib.request.urlopen(request, timeout=1.0) as response:
                if response.status == 200:
                    json.loads(response.read().decode("utf-8"))
                    return True
        except (OSError, urllib.error.URLError, TimeoutError, ValueError):
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)


class OllamaTaskPlanner:
    def __init__(self, model: str = "qwen2.5:1.5b", base_url: str = "http://127.0.0.1:11434",
                 timeout: float = 25.0) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._start_attempted = False

    def _request(self, text: str, context: dict | None = None) -> dict:
        payload = json.dumps({
            "model": self.model,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": (
                    "Observed simulator state (use only as current facts):\n"
                    + json.dumps(context, ensure_ascii=False, default=str)
                    + "\nUser objective: " + text
                    if context is not None else text
                )},
            ],
            "options": {"temperature": 0.0},
        }).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + "/api/chat", data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (OSError, urllib.error.URLError, TimeoutError):
            if self._start_attempted or not shutil.which("ollama"):
                raise
            self._start_attempted = True
            subprocess.Popen(
                ["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if not wait_for_ollama(self.base_url, timeout_s=min(15.0, self.timeout)):
                raise TimeoutError("Ollama HTTP API did not become ready after startup.")
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        content = result.get("message", {}).get("content", "")
        if not isinstance(content, str):
            raise ValueError("Ollama returned no text content.")
        try:
            decoded = json.loads(content)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", content, re.DOTALL)
            if match is None:
                raise ValueError("Ollama did not return a JSON task plan.")
            decoded = json.loads(match.group(0))
        if not isinstance(decoded, dict):
            raise ValueError("Task plan must be a JSON object.")
        return decoded

    def plan(self, text: str, *, context: dict | None = None) -> ParsedTask | None:
        """Return a validated primitive-action plan grounded in current state."""
        try:
            payload = self._request(text, context=context)
            raw_steps = payload.get("steps")
            if not isinstance(raw_steps, list) or not 1 <= len(raw_steps) <= 6:
                return None
            steps: list[MotionStep] = []
            for item in raw_steps:
                if not isinstance(item, dict) or set(item) != {"action", "seconds"}:
                    return None
                name = item["action"]
                seconds = item["seconds"]
                if name not in _ACTIONS or isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
                    return None
                if not 0.1 <= float(seconds) <= 3.0:
                    return None
                axis, value = _ACTIONS[name]
                action = [0.0] * 18
                action[axis] = value
                steps.append(MotionStep(name.replace("_", " "), tuple(action), float(seconds)))
            return ParsedTask(tuple(steps))
        except (OSError, ValueError, TypeError, KeyError, urllib.error.URLError, TimeoutError):
            return None

import json
from types import SimpleNamespace

import numpy as np
import pytest

from rox.core.memory import MemoryItem, MemoryStore
from .assistant import Planner, execute_plan
from .perception import Detection, project_to_plane, triangulate


class ReplyRouter:
    def __init__(self, reply):
        self.reply = reply
        self.prompt = None

    def generate(self, task, prompt):
        self.prompt = prompt
        return SimpleNamespace(text=json.dumps(self.reply))


def test_planner_validates_and_retrieves_memory(tmp_path, monkeypatch):
    monkeypatch.setenv("ROX_REASONING_MODEL", "test-model")
    memory = MemoryStore(tmp_path)
    memory.add(MemoryItem(kind="preference", content="The user calls the red block a cube."))
    planner = Planner(memory)
    router = ReplyRouter({"task": "pick"})
    planner.router = router
    assert planner.plan("pick the red block") == {"task": "pick"}
    assert "calls the red block a cube" in router.prompt
    assert planner.recent
    router.reply = {"task": "pick", "joints": {"torso": 100}}
    with pytest.raises(ValueError):
        planner.plan("pick")
    router.reply = {"task": "respond", "reply": "Hello."}
    assert planner.plan("hello")["reply"] == "Hello."
    router.reply = {"task": "sequence", "steps": ["navigate", "pick"]}
    assert planner.plan("go pick it up")["steps"] == ["navigate", "pick"]
    router.reply = {"task": "sequence", "steps": ["pick", "disable_safety"]}
    with pytest.raises(ValueError):
        planner.plan("invalid")
    assert MemoryStore(tmp_path).search("red block")


def test_planner_rejects_empty_model_output(tmp_path, monkeypatch):
    monkeypatch.setenv("ROX_REASONING_MODEL", "test-model")
    planner = Planner(MemoryStore(tmp_path))

    class EmptyRouter:
        def generate(self, task, prompt):
            return SimpleNamespace(text="")

    planner.router = EmptyRouter()
    with pytest.raises(ValueError, match="empty response"):
        planner.plan("hello")


def test_calibrated_ray_intersection():
    frame = {"origin": [0,1,0], "basis": [[1,0,0],[0,0,-1],[0,1,0]],
             "plane_normal": [0,1,0], "plane_point": [0,.08,0], "fov": 70}
    assert np.allclose(project_to_plane(frame, 320, 240, 640, 480), [0,.08,0])
    frame["basis"] = [[1,0,0],[0,1,0],[0,0,1]]
    assert project_to_plane(frame, 320, 240, 640, 480) is None


def test_sequence_stops_after_failure():
    calls = []
    class Controller:
        def run(self, task):
            calls.append(task)
            return {"success": task != "navigate", "reason": "test result"}
    result = execute_plan({"task": "sequence", "steps": ["inspect", "navigate", "pick"]}, Controller())
    assert not result["success"]
    assert calls == ["inspect", "navigate"]
    with pytest.raises(ValueError):
        execute_plan({"task": "sequence", "steps": ["pick", "invalid"]}, Controller())
    assert calls == ["inspect", "navigate"]


def test_multiview_depth_requires_independent_cameras():
    point = np.array([0., 1., -2.])
    detections = []
    for name, origin in (("top", np.array([0., 2., 0.])), ("middle", np.array([1., 1., 0.]))):
        ray = point-origin
        detections.append(Detection(name, "red_block", (0,0,10,10), point, 1., 0., .1,
                                    origin, ray/np.linalg.norm(ray)))
    assert triangulate([detections[0], detections[0]]) is None
    position, residual = triangulate(detections)
    assert np.allclose(position, point)
    assert residual < 1e-8

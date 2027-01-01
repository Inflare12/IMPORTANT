from pathlib import Path
from unittest.mock import patch

from rox.robotics_sim.learned_tasks import execute_learned_plan


class FakeCoordinator:
    def run(self, task):
        return {"success": True, "task": task}


def test_missing_learned_checkpoint_fails_closed(tmp_path):
    result = execute_learned_plan({"task": "navigate"}, FakeCoordinator(), tmp_path)
    assert result["success"] is False
    assert "checkpoint missing" in result["reason"].lower()


def test_pick_runs_grasp_then_lift_only_when_each_succeeds(tmp_path):
    (tmp_path / "grasp.zip").touch()
    (tmp_path / "lift.zip").touch()
    calls = []

    def fake_run_policy(coordinator, checkpoint, task):
        calls.append((Path(checkpoint).name, task))
        return {"success": task == "grasp"}

    with patch("rox.robotics_sim.policy.run_policy", side_effect=fake_run_policy):
        result = execute_learned_plan({"task": "pick"}, FakeCoordinator(), tmp_path)

    assert result["success"] is False
    assert calls == [("grasp.zip", "grasp")]


def test_pick_runs_lift_after_verified_grasp(tmp_path):
    (tmp_path / "grasp.zip").touch()
    (tmp_path / "lift.zip").touch()
    calls = []

    def fake_run_policy(coordinator, checkpoint, task):
        calls.append(task)
        return {"success": True}

    with patch("rox.robotics_sim.policy.run_policy", side_effect=fake_run_policy):
        result = execute_learned_plan({"task": "pick"}, FakeCoordinator(), tmp_path)

    assert result["success"] is True
    assert calls == ["grasp", "lift"]


def test_unsupported_place_does_not_use_scripted_fallback(tmp_path):
    result = execute_learned_plan({"task": "place"}, FakeCoordinator(), tmp_path)
    assert result["success"] is False
    assert "no scripted fallback" in result["reason"].lower()

import pytest

from rox.robotics.godot_env import GodotReachEnv


def test_gripper_command_validates_and_requires_verified_success():
    env = object.__new__(GodotReachEnv)
    calls = []
    env._request = lambda method, params=None: calls.append((method, params)) or {
        "success": True, "verified": True, "operation": params["operation"]
    }
    assert env.gripper_command("close", 2)["operation"] == "close"
    assert calls == [("gripper.command", {"operation": "close", "arm": 2})]
    with pytest.raises(ValueError):
        env.gripper_command("squeeze")
    with pytest.raises(ValueError):
        env.gripper_command("open", True)
    env._request = lambda _method, _params=None: {"success": False, "verified": False}
    with pytest.raises(RuntimeError, match="did not verify"):
        env.gripper_command("close")

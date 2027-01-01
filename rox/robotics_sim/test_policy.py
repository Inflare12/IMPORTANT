import numpy as np
import pytest

from .control import Coordinator, joint_limits
from .policy import bounded_target, chassis_local_target, verified_pinch


def test_float32_actions_stay_inside_joint_limits():
    for limit in joint_limits().values():
        for action in (np.float32(-1), np.float32(0), np.float32(1)):
            value = bounded_target(limit, action)
            assert limit.minimum <= value <= limit.maximum


def test_world_target_is_transformed_into_rotated_chassis_frame():
    # Chassis local +X points along world +Z after a quarter-turn.
    basis_columns = np.asarray([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], dtype=float)
    world_target = np.asarray([0, 0, -2], dtype=float)
    local = chassis_local_target(world_target, [0, 0, 0], basis_columns)
    assert np.allclose(local, [2, 0, 0])


def test_chassis_local_target_rejects_invalid_basis():
    with pytest.raises(ValueError):
        chassis_local_target([1, 0, 0], [0, 0, 0], np.zeros((3, 3)))



@pytest.mark.parametrize("task", ["navigate", "pick", "place"])
def test_assistant_executor_fails_closed_for_scripted_tasks(task):
    class Client:
        def __init__(self):
            self.calls = []

        def request(self, operation, **kwargs):
            self.calls.append((operation, kwargs))
            raise AssertionError("A disabled scripted task must not contact the simulator.")

    client = Client()
    coordinator = Coordinator(client, execute=False)
    result = coordinator.run(task)
    assert result["success"] is False
    assert "scripted, not learned" in result["reason"]
    assert client.calls == []



def test_grasp_success_requires_both_finger_contacts():
    assert verified_pinch({"finger_contacts": {"lower": [["RedBlock"], ["RedBlock"]]}})


@pytest.mark.parametrize("contacts", [
    [[], ["RedBlock"]],
    [["RedBlock"], []],
    [["RedBlock"]],
    [["RedBlock"], ["OtherObject"]],
    [],
])
def test_grasp_rejects_one_sided_or_missing_contact(contacts):
    assert not verified_pinch({"finger_contacts": {"lower": contacts}})

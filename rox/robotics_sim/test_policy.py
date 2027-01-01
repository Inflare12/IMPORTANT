import numpy as np
import pytest

from .control import joint_limits
from .policy import bounded_target, chassis_local_target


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

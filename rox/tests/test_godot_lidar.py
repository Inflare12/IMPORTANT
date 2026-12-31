import os
from pathlib import Path

import pytest

from rox.robotics.godot_env import GodotReachEnv
from rox.robotics.sensors import LaserScan
from rox.robotics.navigation import AStarNavigationController, NavigationCommand, OccupancyGrid


def test_python_lidar_adapter_validates_physics_scan_contract():
    env = object.__new__(GodotReachEnv)
    env._request = lambda method, params=None: {
        "source": "godot_physics_raycasts",
        "ranges_m": [6.0, 1.25, 0.0, 2.5],
        "angle_min_rad": -3.141592653589793,
        "angle_increment_rad": 1.5707963267948966,
        "range_min_m": 0.12,
        "range_max_m": 6.0,
        "ray_count": 4,
        "hit_count": 2,
    }
    scan = env.lidar_scan()
    assert isinstance(scan, LaserScan)
    assert scan.ranges_m == (6.0, 1.25, 0.0, 2.5)
    assert scan.nearest_obstacle_m() == 1.25
    assert scan.obstacle_detected(1.5)


def test_python_lidar_adapter_rejects_unidentified_or_malformed_sensor_data():
    env = object.__new__(GodotReachEnv)
    env._request = lambda method, params=None: {"source": "simulator_ground_truth", "ranges_m": [1.0]}
    with pytest.raises(RuntimeError, match="physics raycasts"):
        env.lidar_scan()
    env._request = lambda method, params=None: {
        "source": "godot_physics_raycasts",
        "ranges_m": [float("nan")],
        "angle_min_rad": 0.0,
        "angle_increment_rad": 1.0,
        "range_min_m": 0.1,
        "range_max_m": 5.0,
        "ray_count": 1,
    }
    with pytest.raises(ValueError):
        env.lidar_scan()


def test_live_godot_lidar_uses_physics_raycasts():
    binary = os.environ.get("ROX_GODOT_BIN")
    if not binary:
        pytest.skip("Godot executable is not configured.")
    project = Path(__file__).resolve().parents[1] / "Training"
    env = GodotReachEnv(project, godot_binary=binary, port=5141)
    try:
        env.reset(seed=1)
        scan = env.lidar_scan()
        assert len(scan.ranges_m) == 361
        assert scan.angle_min_rad == pytest.approx(-3.141592653589793)
        assert scan.angle_increment_rad == pytest.approx(2 * 3.141592653589793 / 360)
        assert all(0.0 <= value <= scan.range_max_m for value in scan.ranges_m)
        # The office profile places a real StaticBody3D with a BoxShape3D in front of the robot.
        assert scan.nearest_obstacle_m() is not None
        assert scan.nearest_obstacle_m() < 2.0
    finally:
        env.close()



def test_live_adapter_fuses_lidar_with_explicit_simulator_pose_source():
    env = object.__new__(GodotReachEnv)
    def request(method, params=None):
        if method == "state":
            return {"base_position": [1.0, 0.0, -2.0], "base_yaw": 0.5}
        ranges = [6.0] * 181
        ranges[90] = 1.5
        return {
            "source": "godot_physics_raycasts",
            "ranges_m": ranges,
            "angle_min_rad": -3.141592653589793,
            "angle_increment_rad": 2 * 3.141592653589793 / 180,
            "range_min_m": 0.12,
            "range_max_m": 6.0,
            "ray_count": 181,
            "hit_count": 1,
        }
    env._request = request
    grid = OccupancyGrid(100, 100, resolution_m=0.1, origin_x_m=-5.0, origin_z_m=-7.0)
    result = env.update_navigation_map(grid)
    assert result["pose_source"] == "godot_simulator_ground_truth"
    assert result["sensor_source"] == "godot_physics_raycasts"
    assert result["occupied_endpoints_updated"] == 1
    assert result["pose"].x_m == 1.0
    assert result["pose"].z_m == -2.0



def test_live_sensor_observation_produces_bounded_navigation_command():
    from rox.robotics.navigation import AStarNavigationController

    env = object.__new__(GodotReachEnv)
    def request(method, params=None):
        if method == "state":
            return {"base_position": [0.0, 0.0, 0.0], "base_yaw": 0.0}
        return {
            "source": "godot_physics_raycasts",
            "ranges_m": [6.0] * 361,
            "angle_min_rad": -3.141592653589793,
            "angle_increment_rad": 2 * 3.141592653589793 / 360,
            "range_min_m": 0.12,
            "range_max_m": 6.0,
            "ray_count": 361,
            "hit_count": 0,
        }
    env._request = request
    grid = OccupancyGrid(120, 120, resolution_m=0.1, origin_x_m=-6.0, origin_z_m=-6.0)
    controller = AStarNavigationController(robot_radius_m=0.25)
    command = env.plan_navigation_step(grid, controller, (0.0, -1.0))
    assert command is not None
    assert -1.0 <= command.action_x <= 1.0
    assert -1.0 <= command.action_z <= 1.0
    assert not command.reached_goal



def test_live_lidar_scan_is_refreshed_after_environment_reset():
    binary = os.environ.get("ROX_GODOT_BIN")
    if not binary:
        pytest.skip("Godot executable is not configured.")
    project = Path(__file__).resolve().parents[1] / "Training"
    env = GodotReachEnv(project, godot_binary=binary, port=5142)
    try:
        env.reset(seed=1)
        first = env.lidar_scan()
        first_sequence = first.sequence
        env.reset(seed=2)
        second = env.lidar_scan()
        assert second.sequence > first_sequence
        assert second.ranges_m != first.ranges_m
    finally:
        env.close()



def test_navigation_mission_executor_stops_after_reaching_goal():
    env = object.__new__(GodotReachEnv)
    grid = OccupancyGrid(40, 40, resolution_m=0.1, origin_x_m=-2.0, origin_z_m=-2.0)
    controller = AStarNavigationController(robot_radius_m=0.0)
    env.plan_navigation_step = lambda *_: NavigationCommand(
        0.0, 0.0, True, (0.0, 0.0), ((0.0, 0.0),)
    )
    env.read_scan = lambda: LaserScan.create(
        [6.0], angle_min_rad=0.0, angle_increment_rad=1.0,
        range_min_m=0.12, range_max_m=6.0, sequence=1,
    )
    sent = []
    env.step = lambda action: (sent.append(action.copy()) or (None, 0.0, False, False, {}))

    result = env.navigate_to((0.0, 0.0), grid=grid, controller=controller)
    assert result["status"] == "reached_goal"
    assert result["steps"] == 0
    assert len(sent) == 1
    assert not sent[0].any()


def test_navigation_mission_executor_stops_after_repeated_collision_blocks():
    env = object.__new__(GodotReachEnv)
    grid = OccupancyGrid(40, 40, resolution_m=0.1, origin_x_m=-2.0, origin_z_m=-2.0)
    controller = AStarNavigationController(robot_radius_m=0.0)
    env.plan_navigation_step = lambda *_: NavigationCommand(
        1.0, 0.0, False, (1.0, 0.0), ((0.0, 0.0), (1.0, 0.0))
    )
    sequence = [0]
    def read_scan():
        sequence[0] += 1
        return LaserScan.create(
            [6.0], angle_min_rad=0.0, angle_increment_rad=1.0,
            range_min_m=0.12, range_max_m=6.0, sequence=sequence[0],
        )
    env.read_scan = read_scan
    sent = []
    env.step = lambda action: (
        sent.append(action.copy()) or (None, 0.0, False, False, {"base_collision_blocked": True})
    )

    result = env.navigate_to((1.0, 0.0), grid=grid, controller=controller, max_steps=10)
    assert result["status"] == "blocked_by_collision"
    assert result["steps"] == 3
    assert len(sent) == 4
    assert not sent[-1].any()



def test_navigation_mission_rejects_goal_outside_map_without_moving():
    env = object.__new__(GodotReachEnv)
    grid = OccupancyGrid(40, 40, resolution_m=0.1, origin_x_m=-2.0, origin_z_m=-2.0)
    controller = AStarNavigationController(robot_radius_m=0.0)
    result = env.navigate_to((20.0, 20.0), grid=grid, controller=controller)
    assert result == {"status": "goal_outside_map", "steps": 0}



def test_lidar_minimum_range_is_a_valid_near_field_obstacle_return():
    scan = LaserScan.create(
        [0.12, 6.0],
        angle_min_rad=0.0,
        angle_increment_rad=1.0,
        range_min_m=0.12,
        range_max_m=6.0,
    )
    assert scan.nearest_obstacle_m() == pytest.approx(0.12)



def test_live_godot_navigation_executes_short_open_route_from_lidar():
    binary = os.environ.get("ROX_GODOT_BIN")
    if not binary:
        pytest.skip("Godot executable is not configured.")
    project = Path(__file__).resolve().parents[1] / "Training"
    env = GodotReachEnv(project, godot_binary=binary, port=5143)
    try:
        env.reset(seed=1)  # Office profile, with the route corridor clear.
        state = env._request("state")
        base = state["base_position"]
        goal = (float(base[0]), float(base[2]) - 0.25)
        result = env.navigate_to(goal, max_steps=80, scan_timeout_s=0.75)
        assert result["status"] == "reached_goal", result
        assert result["steps"] > 0
    finally:
        env.close()

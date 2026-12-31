import pytest

from rox.robotics.navigation import AStarNavigationController, AStarPathFollower, OccupancyGrid, Pose2D, ScanMatcherLocalizer, ScanMatchingNavigationController
from rox.robotics.sensors import LaserScan


def test_lidar_scan_updates_occupancy_grid_and_astar_routes_around_obstacle():
    ranges = [6.0] * 361
    ranges[180] = 2.0  # Realistic forward obstacle return at zero radians.
    scan = LaserScan.create(
        ranges,
        angle_min_rad=-3.141592653589793,
        angle_increment_rad=2 * 3.141592653589793 / 360,
        range_min_m=0.12,
        range_max_m=6.0,
    )
    grid = OccupancyGrid(80, 80, resolution_m=0.15, origin_x_m=-6.0, origin_z_m=-6.0)
    assert grid.update_scan(scan, Pose2D(0.0, 0.0, 0.0)) >= 1

    obstacle = grid.world_to_cell(0.0, -2.0)
    assert obstacle is not None
    assert grid.cells[obstacle[1]][obstacle[0]] == OccupancyGrid.OCCUPIED

    path = grid.plan_astar((0.0, 0.0), (0.3, -3.0))
    assert path is not None
    assert len(path) > 2
    for x, z in path:
        cell = grid.world_to_cell(x, z)
        assert cell is not None
        assert grid.is_traversable(cell)


def test_astar_refuses_unknown_or_occupied_goals_by_default():
    grid = OccupancyGrid(20, 20, resolution_m=0.1, origin_x_m=-1.0, origin_z_m=-1.0)
    start = grid.world_to_cell(0.0, 0.0)
    goal = grid.world_to_cell(0.5, 0.5)
    assert start is not None and goal is not None
    grid.cells[start[1]][start[0]] = OccupancyGrid.FREE
    assert grid.plan_astar((0.0, 0.0), (0.5, 0.5)) is None
    grid.cells[goal[1]][goal[0]] = OccupancyGrid.OCCUPIED
    assert grid.plan_astar((0.0, 0.0), (0.5, 0.5), allow_unknown=True) is None


def test_grid_rejects_invalid_dimensions_and_out_of_bounds_pose():
    with pytest.raises(ValueError):
        OccupancyGrid(0, 10)
    grid = OccupancyGrid(10, 10, origin_x_m=0.0, origin_z_m=0.0)
    scan = LaserScan.create(
        [1.0],
        angle_min_rad=0.0,
        angle_increment_rad=1.0,
        range_min_m=0.1,
        range_max_m=5.0,
    )
    with pytest.raises(ValueError, match="outside"):
        grid.update_scan(scan, Pose2D(-1.0, 0.0))



def test_world_to_cell_rejects_coordinates_just_below_negative_origin():
    grid = OccupancyGrid(10, 10, resolution_m=0.1, origin_x_m=0.0, origin_z_m=0.0)
    assert grid.world_to_cell(-0.001, 0.5) is None
    assert grid.world_to_cell(0.5, -0.001) is None



def test_astar_inflates_obstacles_for_robot_footprint():
    grid = OccupancyGrid(40, 40, resolution_m=0.1, origin_x_m=-2.0, origin_z_m=-2.0)
    grid.cells = [[OccupancyGrid.FREE for _ in range(grid.width)] for _ in range(grid.height)]
    obstacle = grid.world_to_cell(0.0, 0.0)
    assert obstacle is not None
    grid.cells[obstacle[1]][obstacle[0]] = OccupancyGrid.OCCUPIED

    path = grid.plan_astar((-1.0, 0.0), (1.0, 0.0), robot_radius_m=0.25)
    assert path is not None
    for x, z in path:
        assert (x * x + z * z) ** 0.5 > 0.25



def test_astar_path_follower_outputs_bounded_axis_commands_and_finishes():
    follower = AStarPathFollower(
        [(0.0, 0.0), (0.0, -1.0), (1.0, -1.0)],
        tolerance_m=0.1,
    )
    first = follower.next_command(Pose2D(0.0, 0.0))
    assert first.action_x == 0.0
    assert first.action_z == -1.0
    assert not first.reached_goal
    turn = follower.next_command(Pose2D(0.0, -1.0))
    assert turn.action_x == 1.0
    assert turn.action_z == 0.0
    final = follower.next_command(Pose2D(1.0, -1.0))
    assert final.reached_goal
    assert final.action_x == 0.0 and final.action_z == 0.0


def test_navigation_controller_replans_when_occupancy_map_revision_changes():
    grid = OccupancyGrid(40, 40, resolution_m=0.1, origin_x_m=-2.0, origin_z_m=-2.0)
    grid.cells = [[OccupancyGrid.FREE for _ in range(grid.width)] for _ in range(grid.height)]
    controller = AStarNavigationController(robot_radius_m=0.0, waypoint_tolerance_m=0.05)
    first = controller.update(grid, Pose2D(0.0, 0.0), (1.0, 0.0))
    assert first is not None
    assert -1.0 <= first.action_x <= 1.0
    assert -1.0 <= first.action_z <= 1.0

    grid.revision += 1  # Represents a newly fused sensor scan.
    second = controller.update(grid, Pose2D(0.2, 0.0), (1.0, 0.0))
    assert second is not None
    assert second.path_world_m != first.path_world_m



def test_navigation_controller_reports_goal_reached_without_needing_unknown_map():
    grid = OccupancyGrid(20, 20, resolution_m=0.1, origin_x_m=-1.0, origin_z_m=-1.0)
    controller = AStarNavigationController(robot_radius_m=0.35, waypoint_tolerance_m=0.1)
    command = controller.update(grid, Pose2D(0.0, 0.0), (0.05, 0.0))
    assert command is not None
    assert command.reached_goal
    assert command.action_x == 0.0 and command.action_z == 0.0


def _localization_test_scan():
    ranges = [6.0] * 361
    for index, distance in ((125, 2.2), (145, 2.0), (180, 2.4), (215, 2.1), (235, 2.3)):
        ranges[index] = distance
    return LaserScan.create(
        ranges,
        angle_min_rad=-3.141592653589793,
        angle_increment_rad=2 * 3.141592653589793 / 360,
        range_min_m=0.12,
        range_max_m=6.0,
    )


def test_scan_matcher_initializes_then_corrects_small_odometry_drift():
    grid = OccupancyGrid(240, 240, resolution_m=0.05, origin_x_m=-6.0, origin_z_m=-6.0)
    localizer = ScanMatcherLocalizer(
        grid,
        search_translation_m=0.2,
        translation_step_m=0.05,
        search_yaw_rad=0.1,
        yaw_step_rad=0.05,
        sample_stride=1,
        minimum_correspondences=3,
        minimum_score=0.3,
    )
    scan = _localization_test_scan()
    first = localizer.update(scan, Pose2D(0.0, 0.0, 0.0))
    assert first is not None
    assert first.matched is False
    assert first.pose == Pose2D(0.0, 0.0, 0.0)

    corrected = localizer.update(scan, Pose2D(0.1, -0.05, 0.05))
    assert corrected is not None
    assert corrected.matched is True
    assert abs(corrected.pose.x_m) <= 0.05
    assert abs(corrected.pose.z_m) <= 0.05
    assert abs(corrected.pose.yaw_rad) <= 0.05
    assert corrected.score >= 0.3


def test_scan_matcher_rejects_scan_without_enough_map_correspondences():
    grid = OccupancyGrid(120, 120, resolution_m=0.1, origin_x_m=-6.0, origin_z_m=-6.0)
    localizer = ScanMatcherLocalizer(
        grid,
        sample_stride=1,
        minimum_correspondences=3,
    )
    first = localizer.update(_localization_test_scan(), Pose2D(0.0, 0.0))
    assert first is not None
    no_returns = LaserScan.create(
        [6.0] * 361,
        angle_min_rad=-3.141592653589793,
        angle_increment_rad=2 * 3.141592653589793 / 360,
        range_min_m=0.12,
        range_max_m=6.0,
    )
    assert localizer.update(no_returns, Pose2D(0.1, 0.0)) is None
    assert localizer.pose == first.pose


def test_scan_matcher_rejects_invalid_search_configuration():
    grid = OccupancyGrid(20, 20)
    with pytest.raises(ValueError):
        ScanMatcherLocalizer(grid, translation_step_m=0.0)
    with pytest.raises(ValueError):
        ScanMatcherLocalizer(grid, minimum_correspondences=0)


def test_scan_matching_navigation_uses_localized_pose_and_stops_on_weak_scan():
    grid = OccupancyGrid(240, 240, resolution_m=0.05, origin_x_m=-6.0, origin_z_m=-6.0)
    grid.cells = [[OccupancyGrid.FREE for _ in range(grid.width)] for _ in range(grid.height)]
    localizer = ScanMatcherLocalizer(
        grid,
        search_translation_m=0.2,
        translation_step_m=0.05,
        search_yaw_rad=0.1,
        yaw_step_rad=0.05,
        sample_stride=1,
        minimum_correspondences=3,
        minimum_score=0.3,
    )
    navigation = ScanMatchingNavigationController(
        localizer,
        AStarNavigationController(robot_radius_m=0.0, waypoint_tolerance_m=0.05),
    )
    scan = _localization_test_scan()
    assert navigation.update(scan, Pose2D(0.0, 0.0), (1.0, 0.0)) is not None
    step = navigation.update(scan, Pose2D(0.1, -0.05, 0.05), (1.0, 0.0))
    assert step is not None
    assert step.localization.matched
    assert abs(step.localization.pose.x_m) <= 0.05
    assert step.command is not None
    assert -1.0 <= step.command.action_x <= 1.0
    assert -1.0 <= step.command.action_z <= 1.0

    no_returns = LaserScan.create(
        [6.0] * 361,
        angle_min_rad=-3.141592653589793,
        angle_increment_rad=2 * 3.141592653589793 / 360,
        range_min_m=0.12,
        range_max_m=6.0,
    )
    assert navigation.update(no_returns, Pose2D(0.1, 0.0), (1.0, 0.0)) is None

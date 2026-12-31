from __future__ import annotations

from dataclasses import dataclass
from heapq import heappop, heappush
from itertools import count
from math import cos, floor, hypot, isfinite, sin
from typing import Iterable

from rox.robotics.sensors import LaserScan


@dataclass(frozen=True)
class Pose2D:
    """Planar sensor pose in the map frame; x/z are metres, yaw is radians."""

    x_m: float
    z_m: float
    yaw_rad: float = 0.0

    def __post_init__(self) -> None:
        if not all(isfinite(value) for value in (self.x_m, self.z_m, self.yaw_rad)):
            raise ValueError("Navigation pose values must be finite.")


@dataclass(frozen=True)
class NavigationCommand:
    """Normalized world-axis base command; action_x maps to Godot axis 0, action_z to axis 1."""

    action_x: float
    action_z: float
    reached_goal: bool
    waypoint_world_m: tuple[float, float] | None
    path_world_m: tuple[tuple[float, float], ...]


class OccupancyGrid:
    """2D occupancy map updated from measured LaserScan rays.

    Cell values are -1 (unknown), 0 (observed free), and 100 (occupied).
    Unknown cells are not traversable by the default planner.
    """

    UNKNOWN = -1
    FREE = 0
    OCCUPIED = 100

    def __init__(
        self,
        width: int,
        height: int,
        *,
        resolution_m: float = 0.1,
        origin_x_m: float = -5.0,
        origin_z_m: float = -5.0,
    ) -> None:
        if (isinstance(width, bool) or isinstance(height, bool)
                or not isinstance(width, int) or not isinstance(height, int)
                or width <= 0 or height <= 0):
            raise ValueError("Occupancy grid dimensions must be positive integers.")
        if not isfinite(resolution_m) or resolution_m <= 0:
            raise ValueError("Grid resolution must be finite and positive.")
        if not isfinite(origin_x_m) or not isfinite(origin_z_m):
            raise ValueError("Grid origin must be finite.")
        self.width = int(width)
        self.height = int(height)
        self.resolution_m = float(resolution_m)
        self.origin_x_m = float(origin_x_m)
        self.origin_z_m = float(origin_z_m)
        self.cells = [[self.UNKNOWN for _ in range(self.width)] for _ in range(self.height)]
        self.revision = 0

    def world_to_cell(self, x_m: float, z_m: float) -> tuple[int, int] | None:
        if not isfinite(x_m) or not isfinite(z_m):
            raise ValueError("World coordinates must be finite.")
        col = floor((x_m - self.origin_x_m) / self.resolution_m)
        row = floor((z_m - self.origin_z_m) / self.resolution_m)
        if 0 <= col < self.width and 0 <= row < self.height:
            return col, row
        return None

    def cell_to_world(self, cell: tuple[int, int]) -> tuple[float, float]:
        col, row = cell
        self._validate_cell(cell)
        return (
            self.origin_x_m + (col + 0.5) * self.resolution_m,
            self.origin_z_m + (row + 0.5) * self.resolution_m,
        )

    @staticmethod
    def _line_cells(start: tuple[int, int], end: tuple[int, int]) -> Iterable[tuple[int, int]]:
        x0, y0 = start
        x1, y1 = end
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        error = dx - dy
        while True:
            yield x0, y0
            if x0 == x1 and y0 == y1:
                break
            twice = 2 * error
            if twice > -dy:
                error -= dy
                x0 += sx
            if twice < dx:
                error += dx
                y0 += sy

    def update_scan(self, scan: LaserScan, pose: Pose2D) -> int:
        """Integrate one scan. Returns the number of occupied endpoints observed."""
        origin = self.world_to_cell(pose.x_m, pose.z_m)
        if origin is None:
            raise ValueError("Sensor pose lies outside the occupancy grid.")
        occupied_endpoints: set[tuple[int, int]] = set()
        for index, measured_range in enumerate(scan.ranges_m):
            angle = scan.angle_min_rad + index * scan.angle_increment_rad
            local_x = sin(angle)
            local_z = -cos(angle)
            world_dx = cos(pose.yaw_rad) * local_x + sin(pose.yaw_rad) * local_z
            world_dz = -sin(pose.yaw_rad) * local_x + cos(pose.yaw_rad) * local_z
            has_return = measured_range < scan.range_max_m - 1e-6
            distance = max(measured_range, scan.range_min_m) if has_return else scan.range_max_m
            endpoint = self.world_to_cell(
                pose.x_m + world_dx * distance,
                pose.z_m + world_dz * distance,
            )
            hit_inside_map = has_return and endpoint is not None
            if endpoint is None:
                # Clip a ray at the map boundary rather than inventing an endpoint.
                low, high = 0.0, distance
                for _ in range(24):
                    middle = (low + high) * 0.5
                    candidate = self.world_to_cell(
                        pose.x_m + world_dx * middle,
                        pose.z_m + world_dz * middle,
                    )
                    if candidate is None:
                        high = middle
                    else:
                        low = middle
                        endpoint = candidate
                if endpoint is None:
                    continue
            ray_cells = list(self._line_cells(origin, endpoint))
            free_cells = ray_cells[:-1] if hit_inside_map else ray_cells
            for col, row in free_cells:
                self.cells[row][col] = self.FREE
            if hit_inside_map:
                occupied_endpoints.add(endpoint)
        # Apply obstacle endpoints after all free rays so a neighbouring ray
        # cannot erase an obstacle merely because both cross the same grid cell.
        for col, row in occupied_endpoints:
            self.cells[row][col] = self.OCCUPIED
        self.revision += 1
        return len(occupied_endpoints)

    def is_traversable(self, cell: tuple[int, int], *, allow_unknown: bool = False) -> bool:
        self._validate_cell(cell)
        col, row = cell
        value = self.cells[row][col]
        return value == self.FREE or (allow_unknown and value == self.UNKNOWN)

    def _validate_cell(self, cell: tuple[int, int]) -> None:
        col, row = cell
        if not (0 <= col < self.width and 0 <= row < self.height):
            raise ValueError("Grid cell is outside the map.")

    def plan_astar(
        self,
        start_world: tuple[float, float],
        goal_world: tuple[float, float],
        *,
        allow_unknown: bool = False,
        robot_radius_m: float = 0.35,
    ) -> list[tuple[float, float]] | None:
        """Plan an 8-connected path with circular footprint inflation."""
        if not isfinite(robot_radius_m) or robot_radius_m < 0:
            raise ValueError("Robot radius must be finite and non-negative.")
        start = self.world_to_cell(*start_world)
        goal = self.world_to_cell(*goal_world)
        if start is None or goal is None:
            raise ValueError("Start and goal must lie inside the occupancy grid.")
        radius_cells = int(robot_radius_m / self.resolution_m + 0.999999)

        def traversable_with_clearance(cell: tuple[int, int]) -> bool:
            if not self.is_traversable(cell, allow_unknown=allow_unknown):
                return False
            if radius_cells == 0:
                return True
            col, row = cell
            for dz in range(-radius_cells, radius_cells + 1):
                for dx in range(-radius_cells, radius_cells + 1):
                    if dx * dx + dz * dz > radius_cells * radius_cells:
                        continue
                    nearby = (col + dx, row + dz)
                    if not (0 <= nearby[0] < self.width and 0 <= nearby[1] < self.height):
                        return False
                    if self.cells[nearby[1]][nearby[0]] == self.OCCUPIED:
                        return False
                    if self.cells[nearby[1]][nearby[0]] == self.UNKNOWN and not allow_unknown:
                        return False
            return True

        if not traversable_with_clearance(start) or not traversable_with_clearance(goal):
            return None
        serial = count()
        frontier: list[tuple[float, int, tuple[int, int]]] = []
        heappush(frontier, (0.0, next(serial), start))
        costs = {start: 0.0}
        parents: dict[tuple[int, int], tuple[int, int]] = {}
        directions = (
            (-1, 0, 1.0), (1, 0, 1.0), (0, -1, 1.0), (0, 1, 1.0),
            (-1, -1, 1.41421356237), (-1, 1, 1.41421356237),
            (1, -1, 1.41421356237), (1, 1, 1.41421356237),
        )
        while frontier:
            _, _, current = heappop(frontier)
            if current == goal:
                cells = [current]
                while current in parents:
                    current = parents[current]
                    cells.append(current)
                cells.reverse()
                return [self.cell_to_world(cell) for cell in cells]
            current_cost = costs[current]
            for dx, dz, step_cost in directions:
                neighbour = (current[0] + dx, current[1] + dz)
                if not (0 <= neighbour[0] < self.width and 0 <= neighbour[1] < self.height):
                    continue
                if not traversable_with_clearance(neighbour):
                    continue
                if dx and dz:
                    side_a = (current[0] + dx, current[1])
                    side_b = (current[0], current[1] + dz)
                    if not traversable_with_clearance(side_a):
                        continue
                    if not traversable_with_clearance(side_b):
                        continue
                candidate = current_cost + step_cost
                if candidate >= costs.get(neighbour, float("inf")):
                    continue
                costs[neighbour] = candidate
                parents[neighbour] = current
                heuristic = hypot(goal[0] - neighbour[0], goal[1] - neighbour[1])
                heappush(frontier, (candidate + heuristic, next(serial), neighbour))
        return None


class AStarPathFollower:
    """Convert an A* path into bounded world-axis base commands."""

    def __init__(self, path: Iterable[tuple[float, float]], *, tolerance_m: float = 0.08) -> None:
        points = tuple((float(x), float(z)) for x, z in path)
        if not points or any(not isfinite(value) for point in points for value in point):
            raise ValueError("A path follower requires finite waypoints.")
        if not isfinite(tolerance_m) or tolerance_m <= 0:
            raise ValueError("Waypoint tolerance must be finite and positive.")
        self.path = points
        self.tolerance_m = tolerance_m
        self._index = 0

    def next_command(self, pose: Pose2D) -> NavigationCommand:
        while self._index < len(self.path) - 1:
            target = self.path[self._index]
            if hypot(target[0] - pose.x_m, target[1] - pose.z_m) > self.tolerance_m:
                break
            self._index += 1
        target = self.path[self._index]
        dx = target[0] - pose.x_m
        dz = target[1] - pose.z_m
        distance = hypot(dx, dz)
        if self._index == len(self.path) - 1 and distance <= self.tolerance_m:
            return NavigationCommand(0.0, 0.0, True, target, self.path)
        scale = max(abs(dx), abs(dz))
        if scale <= 1e-9:
            return NavigationCommand(0.0, 0.0, False, target, self.path)
        return NavigationCommand(
            max(-1.0, min(1.0, dx / scale)),
            max(-1.0, min(1.0, dz / scale)),
            False,
            target,
            self.path,
        )


class AStarNavigationController:
    """Replan on map revisions and produce the next bounded base command."""

    def __init__(self, *, robot_radius_m: float = 0.35, waypoint_tolerance_m: float = 0.08) -> None:
        if not isfinite(robot_radius_m) or robot_radius_m < 0:
            raise ValueError("Robot radius must be finite and non-negative.")
        if not isfinite(waypoint_tolerance_m) or waypoint_tolerance_m <= 0:
            raise ValueError("Waypoint tolerance must be finite and positive.")
        self.robot_radius_m = robot_radius_m
        self.waypoint_tolerance_m = waypoint_tolerance_m
        self._goal: tuple[float, float] | None = None
        self._grid_revision = -1
        self._follower: AStarPathFollower | None = None

    def update(
        self,
        grid: OccupancyGrid,
        pose: Pose2D,
        goal_world: tuple[float, float],
    ) -> NavigationCommand | None:
        if not isinstance(goal_world, (tuple, list)) or len(goal_world) != 2:
            raise ValueError("Navigation goal must contain exactly two coordinates.")
        goal = (float(goal_world[0]), float(goal_world[1]))
        if not all(isfinite(value) for value in goal):
            raise ValueError("Navigation goal must contain finite coordinates.")
        if hypot(pose.x_m - goal[0], pose.z_m - goal[1]) <= self.waypoint_tolerance_m:
            self._goal = goal
            self._grid_revision = grid.revision
            self._follower = None
            return NavigationCommand(0.0, 0.0, True, goal, ((pose.x_m, pose.z_m),))
        if self._follower is None or self._goal != goal or self._grid_revision != grid.revision:
            path = grid.plan_astar(
                (pose.x_m, pose.z_m),
                goal,
                robot_radius_m=self.robot_radius_m,
            )
            self._goal = goal
            self._grid_revision = grid.revision
            self._follower = AStarPathFollower(path, tolerance_m=self.waypoint_tolerance_m) if path else None
        if self._follower is None:
            return None
        return self._follower.next_command(pose)


@dataclass(frozen=True)
class LocalizationResult:
    """Pose estimate from scan-to-occupancy-grid matching."""

    pose: Pose2D
    score: float
    matched: bool
    map_revision: int


class ScanMatcherLocalizer:
    """Small 2D correlative scan matcher with an occupancy-grid submap.

    The first scan initializes the map at the supplied odometry pose. Later
    scans search a bounded neighbourhood around odometry and align measured
    endpoints against previously occupied cells. If evidence is insufficient,
    the update is rejected instead of silently treating odometry as localization.
    This is a lightweight local SLAM baseline, not a production loop-closure system.
    """

    def __init__(
        self,
        grid: OccupancyGrid,
        *,
        search_translation_m: float = 0.25,
        translation_step_m: float | None = None,
        search_yaw_rad: float = 0.20,
        yaw_step_rad: float = 0.05,
        sample_stride: int = 4,
        minimum_correspondences: int = 4,
        minimum_score: float = 0.35,
        free_space_penalty: float = 0.25,
    ) -> None:
        values = (search_translation_m, search_yaw_rad, yaw_step_rad, minimum_score, free_space_penalty)
        if not all(isfinite(value) for value in values):
            raise ValueError("Scan matcher settings must be finite.")
        if search_translation_m < 0 or search_yaw_rad < 0 or yaw_step_rad <= 0:
            raise ValueError("Scan matcher search bounds/steps are invalid.")
        step = translation_step_m if translation_step_m is not None else grid.resolution_m
        if not isfinite(step) or step <= 0:
            raise ValueError("Translation step must be finite and positive.")
        if isinstance(sample_stride, bool) or not isinstance(sample_stride, int) or sample_stride <= 0:
            raise ValueError("Sample stride must be a positive integer.")
        if isinstance(minimum_correspondences, bool) or not isinstance(minimum_correspondences, int) or minimum_correspondences < 1:
            raise ValueError("Minimum correspondences must be a positive integer.")
        if not 0.0 <= minimum_score <= 1.0 or not 0.0 <= free_space_penalty <= 1.0:
            raise ValueError("Scan matcher score parameters must be in [0, 1].")
        self.grid = grid
        self.search_translation_m = search_translation_m
        self.translation_step_m = step
        self.search_yaw_rad = search_yaw_rad
        self.yaw_step_rad = yaw_step_rad
        self.sample_stride = sample_stride
        self.minimum_correspondences = minimum_correspondences
        self.minimum_score = minimum_score
        self.free_space_penalty = free_space_penalty
        self._initialized = False
        self._pose: Pose2D | None = None

    @property
    def pose(self) -> Pose2D | None:
        return self._pose

    @staticmethod
    def _angle_error(a: float, b: float) -> float:
        from math import atan2
        return atan2(sin(a - b), cos(a - b))

    def _score(self, scan: LaserScan, candidate: Pose2D) -> tuple[float, int]:
        occupied = 0
        free = 0
        known = 0
        for index in range(0, len(scan.ranges_m), self.sample_stride):
            distance = scan.ranges_m[index]
            if distance >= scan.range_max_m - 1e-6 or distance < scan.range_min_m:
                continue
            angle = scan.angle_min_rad + index * scan.angle_increment_rad
            local_x = sin(angle) * distance
            local_z = -cos(angle) * distance
            world_x = candidate.x_m + cos(candidate.yaw_rad) * local_x + sin(candidate.yaw_rad) * local_z
            world_z = candidate.z_m - sin(candidate.yaw_rad) * local_x + cos(candidate.yaw_rad) * local_z
            cell = self.grid.world_to_cell(world_x, world_z)
            if cell is None:
                continue
            col, row = cell
            value = self.grid.cells[row][col]
            if value == OccupancyGrid.OCCUPIED:
                occupied += 1
                known += 1
            elif value == OccupancyGrid.FREE:
                free += 1
                known += 1
        if known < self.minimum_correspondences:
            return -1.0, known
        return (occupied - self.free_space_penalty * free) / known, known

    def update(self, scan: LaserScan, odometry_pose: Pose2D) -> LocalizationResult | None:
        """Match a scan near odometry, integrate it, or reject weak evidence."""
        if not self._initialized:
            self.grid.update_scan(scan, odometry_pose)
            self._pose = odometry_pose
            self._initialized = True
            return LocalizationResult(odometry_pose, 1.0, False, self.grid.revision)

        translation_steps = int(self.search_translation_m / self.translation_step_m + 1e-9)
        yaw_steps = int(self.search_yaw_rad / self.yaw_step_rad + 1e-9)
        best_pose: Pose2D | None = None
        best_score = -1.0
        best_known = 0
        for ix in range(-translation_steps, translation_steps + 1):
            x = odometry_pose.x_m + ix * self.translation_step_m
            for iz in range(-translation_steps, translation_steps + 1):
                z = odometry_pose.z_m + iz * self.translation_step_m
                for iyaw in range(-yaw_steps, yaw_steps + 1):
                    yaw = odometry_pose.yaw_rad + iyaw * self.yaw_step_rad
                    candidate = Pose2D(x, z, yaw)
                    score, known = self._score(scan, candidate)
                    if score > best_score or (score == best_score and known > best_known):
                        best_pose, best_score, best_known = candidate, score, known

        if best_pose is None or best_score < self.minimum_score:
            return None
        self.grid.update_scan(scan, best_pose)
        self._pose = best_pose
        return LocalizationResult(best_pose, best_score, True, self.grid.revision)


@dataclass(frozen=True)
class LocalizedNavigationStep:
    localization: LocalizationResult
    command: NavigationCommand | None


class ScanMatchingNavigationController:
    """Fuse LiDAR localization and A* planning; never plan from a rejected scan."""

    def __init__(
        self,
        localizer: ScanMatcherLocalizer,
        planner: AStarNavigationController | None = None,
    ) -> None:
        self.localizer = localizer
        self.planner = planner or AStarNavigationController()

    def update(
        self,
        scan: LaserScan,
        odometry_pose: Pose2D,
        goal_world: tuple[float, float],
    ) -> LocalizedNavigationStep | None:
        localization = self.localizer.update(scan, odometry_pose)
        if localization is None:
            return None
        command = self.planner.update(self.localizer.grid, localization.pose, goal_world)
        return LocalizedNavigationStep(localization, command)

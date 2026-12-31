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

"""Shortest-path helpers over the merged WorldMap: one BFS per tick serves all mice."""

from collections import deque
from collections.abc import Collection, Iterable

from models.geometry import Point, neighbours
from models.world import WorldMap

DistanceField = dict[Point, int]


def distance_field(
    world: WorldMap,
    goals: Iterable[Point],
    *,
    blocked: Collection[Point] = (),
    allowed: Collection[Point] | None = None,
    max_dist: int | None = None,
) -> DistanceField:
    """Multi-source reverse BFS over known walkable cells.

    Maps each reachable cell to its step distance to the nearest goal. Unknown cells are not
    expanded (a full-map BFS is too slow for one turn). Blocked cells are never entered and
    blocked or non-walkable goals are dropped. Allies are not obstacles here: passing
    through mice is allowed, only end cells conflict.
    """
    dist: DistanceField = {}
    queue: deque[Point] = deque()
    for goal in goals:
        if goal in dist or goal in blocked or not world.is_walkable(goal):
            continue
        if allowed is not None and goal not in allowed:
            continue
        dist[goal] = 0
        queue.append(goal)
    while queue:
        current = queue.popleft()
        next_dist = dist[current] + 1
        if max_dist is not None and next_dist > max_dist:
            continue
        for cell in neighbours(current):
            if cell in dist or cell in blocked or not world.is_walkable(cell):
                continue
            if allowed is not None and cell not in allowed:
                continue
            dist[cell] = next_dist
            queue.append(cell)
    return dist


def descend(
    world: WorldMap,
    field: DistanceField,
    start: Point,
    steps: int,
    *,
    forbidden_end: Collection[Point] = (),
) -> list[Point]:
    """Walk down the distance field for up to `steps` cells (start cell excluded).

    Ties go to the less visited cell, then to the smaller coordinate (deterministic).
    The path is trimmed from the end while it finishes on a forbidden cell, because a
    move may pass through other mice but must not stop on an occupied or reserved cell.
    Returns [] when `start` is not in the field.
    """
    if start not in field:
        return []
    path: list[Point] = []
    current = start
    for _ in range(steps):
        wanted = field[current] - 1
        if wanted < 0:
            break
        options = [cell for cell in neighbours(current) if field.get(cell) == wanted]
        if not options:
            break
        current = min(options, key=lambda cell: (world.visits[cell], cell))
        path.append(current)
    return trim_end(path, forbidden_end)


def trim_end(path: list[Point], forbidden_end: Collection[Point]) -> list[Point]:
    """Drop trailing cells while the path would finish on a forbidden cell."""
    trimmed = list(path)
    while trimmed and trimmed[-1] in forbidden_end:
        trimmed.pop()
    return trimmed


def escape_path(
    world: WorldMap,
    start: Point,
    danger: Collection[Point],
    steps: int,
    *,
    forbidden_end: Collection[Point] = (),
) -> list[Point]:
    """Shortest walk to the nearest walkable cell outside `danger`, within `steps`.

    Danger cells may be crossed on the way out. Returns [] when no safe cell is in reach.
    """
    dist = {start: 0}
    previous: dict[Point, Point | None] = {start: None}
    queue: deque[Point] = deque([start])
    while queue:
        current = queue.popleft()
        if current != start and current not in danger and current not in forbidden_end:
            path: list[Point] = []
            cursor: Point | None = current
            while cursor is not None and cursor != start:
                path.append(cursor)
                cursor = previous[cursor]
            path.reverse()
            return path
        if dist[current] >= steps:
            continue
        for cell in neighbours(current):
            if cell in dist or not world.is_walkable(cell):
                continue
            dist[cell] = dist[current] + 1
            previous[cell] = current
            queue.append(cell)
    return []

"""Greedy exploration, coin collection, and evacuation strategy."""

from collections import deque
from typing import Any

from models.arena import Arena, Mouse
from models.geometry import neighbours

BALL_SPEED = 6
DIRECTIONS = {
    "up": (0, -1),
    "right": (1, 0),
    "down": (0, 1),
    "left": (-1, 0),
}
CLOCKWISE = {
    "up": "right",
    "right": "down",
    "down": "left",
    "left": "up",
}


class CoinEvacuationStrategy:
    """Explore toward the center, collect nearby coins, and evacuate."""

    def decide(self, state: Arena) -> dict[str, Any] | None:
        if not state.mice:
            return None

        commands: list[dict[str, Any]] = []
        occupied = {mouse.position for mouse in state.mice}
        reserved: set[tuple[int, int]] = set()
        center = (state.size[0] // 2, state.size[1] // 2)
        dangerous = _ball_danger_cells(state)

        mice = sorted(state.mice, key=lambda mouse: (mouse.pocket.coins == 0, mouse.id))

        for mouse in mice:
            blocked = (occupied - {mouse.position}) | reserved | dangerous
            path: list[tuple[int, int]] = []

            if mouse.pocket.coins and state.evacuation_cells:
                path = _find_path(
                    mouse,
                    state.evacuation_cells,
                    state.cells,
                    state.walls,
                    state.size,
                    blocked,
                )

            if not path and not mouse.pocket.coins:
                closer_coins = {
                    coin
                    for coin in state.coins
                    if _distance(coin, center) <= _distance(mouse.position, center)
                }
                coin_path = _find_path(
                    mouse,
                    closer_coins,
                    state.cells,
                    state.walls,
                    state.size,
                    blocked,
                )

                if coin_path:
                    path = coin_path

            if not path:
                path = _find_frontier_path(
                    mouse,
                    center,
                    state.cells,
                    state.walls,
                    state.size,
                    blocked,
                )

            if path:
                path = path[: mouse.speed]
                endpoint = path[-1]
                reserved.add(endpoint)
                commands.append({"id": mouse.id, "path": [list(point) for point in path]})
            else:
                if _is_frontier(
                    mouse.position,
                    center,
                    state.cells,
                    state.walls,
                    state.size,
                    blocked,
                ):
                    facing = CLOCKWISE.get(mouse.facing)
                    if facing is not None:
                        commands.append({"id": mouse.id, "facing": facing})

        if not commands:
            return None

        return {
            "roundId": state.round_id,
            "turnNo": state.turn_no,
            "mice": commands,
        }


def _distance(a: tuple[int, int], b: tuple[int, int]) -> int:
    """Return Manhattan distance."""
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _reconstruct_path(
    previous: dict[
        tuple[int, int],
        tuple[int, int] | None,
    ],
    target: tuple[int, int],
) -> list[tuple[int, int]]:
    """Reconstruct a path from BFS predecessor data."""
    path: list[tuple[int, int]] = []
    cursor = target

    while previous[cursor] is not None:
        path.append(cursor)
        parent = previous[cursor]
        if parent is None:
            break
        cursor = parent

    path.reverse()
    return path


def _find_path(
    mouse: Mouse,
    targets: set[tuple[int, int]] | frozenset[tuple[int, int]],
    cells: frozenset[tuple[int, int]],
    walls: frozenset[tuple[int, int]],
    size: tuple[int, int],
    blocked: set[tuple[int, int]],
) -> list[tuple[int, int]]:
    """Return the shortest known path to a reachable target."""
    start = mouse.position
    goals = set(targets) - blocked
    if not goals:
        return []

    walkable = (set(cells) | {start}) - set(walls)
    width, height = size
    queue = deque([start])
    previous: dict[tuple[int, int], tuple[int, int] | None] = {start: None}

    while queue:
        current = queue.popleft()

        if current in goals:
            return _reconstruct_path(previous, current)

        for neighbour in neighbours(current):
            x, y = neighbour
            if not (0 <= x < width and 0 <= y < height):
                continue
            if neighbour not in walkable or neighbour in previous:
                continue
            if neighbour in blocked:
                continue

            queue.append(neighbour)
            previous[neighbour] = current

    return []


def _find_frontier_path(
    mouse: Mouse,
    center: tuple[int, int],
    cells: frozenset[tuple[int, int]],
    walls: frozenset[tuple[int, int]],
    size: tuple[int, int],
    blocked: set[tuple[int, int]],
) -> list[tuple[int, int]]:
    """Find a shortest known path to a visible exploration frontier."""
    start = mouse.position
    walkable = (set(cells) | {start}) - set(walls)
    width, height = size

    queue = deque([start])
    previous: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
    best_path: list[tuple[int, int]] | None = None
    best_score: tuple[int, int, tuple[int, int]] | None = None

    while queue:
        current = queue.popleft()

        for next_cell in neighbours(current):
            x, y = next_cell
            if not (0 <= x < width and 0 <= y < height):
                continue
            if next_cell in walkable or next_cell in walls or next_cell in blocked:
                continue
            if _distance(next_cell, center) >= _distance(current, center):
                continue

            path = _reconstruct_path(previous, current)
            score = (_distance(next_cell, center), len(path), current)

            if best_score is None or score < best_score:
                best_score = score
                best_path = path

        for next_cell in neighbours(current):
            x, y = next_cell
            if not (0 <= x < width and 0 <= y < height):
                continue
            if next_cell not in walkable or next_cell in previous:
                continue
            if next_cell in blocked:
                continue

            queue.append(next_cell)
            previous[next_cell] = current

    return best_path or []


def _ball_danger_cells(state: Arena) -> set[tuple[int, int]]:
    """Estimate visible rolling-ball paths for the current turn."""
    dangerous: set[tuple[int, int]] = set()
    width, height = state.size

    for ball in state.balls:
        dangerous.add(ball.position)
        direction = DIRECTIONS.get(ball.facing)
        if direction is None:
            continue

        dx, dy = direction
        for step in range(1, BALL_SPEED + 1):
            position = (
                ball.position[0] + dx * step,
                ball.position[1] + dy * step,
            )
            x, y = position

            if not (0 <= x < width and 0 <= y < height):
                break
            if position in state.walls:
                break

            dangerous.add(position)

    return dangerous


def _is_frontier(
    position: tuple[int, int],
    center: tuple[int, int],
    cells: frozenset[tuple[int, int]],
    walls: frozenset[tuple[int, int]],
    size: tuple[int, int],
    blocked: set[tuple[int, int]],
) -> bool:
    """Return whether a position borders an unknown cell closer to the center."""
    width, height = size
    known = set(cells) | set(walls)

    for next_cell in neighbours(position):
        x, y = next_cell
        if not (0 <= x < width and 0 <= y < height):
            continue
        if next_cell in known or next_cell in blocked:
            continue
        if _distance(next_cell, center) < _distance(position, center):
            return True

    return False

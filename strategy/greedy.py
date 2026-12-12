"""Greedy coin collection and evacuation strategy."""

from collections import deque
from typing import Any

from models.arena import Arena, Mouse
from models.geometry import neighbours


class CoinEvacuationStrategy:
    """Collect visible coins and evacuate mice carrying coins."""

    def decide(self, state: Arena) -> dict[str, Any] | None:
        if not state.mice:
            return None

        commands: list[dict[str, Any]] = []
        occupied = {mouse.position for mouse in state.mice}
        reserved: set[tuple[int, int]] = set()

        mice = sorted(state.mice, key=lambda mouse: (mouse.pocket.coins == 0, mouse.id))

        for mouse in mice:
            targets = state.evacuation_cells if mouse.pocket.coins else set(state.coins)

            blocked = (occupied - {mouse.position}) | reserved
            path = _find_path(
                mouse,
                targets,
                state.cells,
                state.walls,
                state.size,
                blocked,
            )

            if not path:
                continue

            path = path[: mouse.speed]
            if not path:
                continue

            endpoint = path[-1]
            reserved.add(endpoint)
            commands.append({"id": mouse.id, "path": [list(point) for point in path]})

        if not commands:
            return None

        return {
            "roundId": state.round_id,
            "turnNo": state.turn_no,
            "mice": commands,
        }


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
            path: list[tuple[int, int]] = []
            cursor = current
            while previous[cursor] is not None:
                path.append(cursor)
                parent = previous[cursor]
                if parent is None:
                    break
                cursor = parent
            path.reverse()
            return path

        for neighbour in neighbours(current):
            x, y = neighbour
            if not (0 <= x < width and 0 <= y < height):
                continue
            if neighbour not in walkable or neighbour in previous:
                continue
            queue.append(neighbour)
            previous[neighbour] = current

    return []

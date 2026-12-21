"""Round-scoped memory of what the squad has seen: map, exits, visits and the frontier."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from models.arena import Arena
from models.geometry import Point, neighbours


@dataclass
class WorldMap:
    """Merged view over many arena snapshots. A new round id wipes everything."""

    round_id: str | None = None
    size: Point = (0, 0)
    walls: set[Point] = field(default_factory=set)
    cells: set[Point] = field(default_factory=set)
    exits: set[Point] = field(default_factory=set)
    frontier: set[Point] = field(default_factory=set)
    visits: Counter[Point] = field(default_factory=Counter)
    traps: dict[Point, int] = field(default_factory=dict)
    trail: set[Point] = field(default_factory=set)
    last_turn: int = -1

    def reset(self, round_id: str | None = None) -> None:
        self.round_id = round_id
        self.size = (0, 0)
        self.walls.clear()
        self.cells.clear()
        self.exits.clear()
        self.frontier.clear()
        self.visits.clear()
        self.last_turn = -1
        self.traps.clear()
        self.trail.clear()

    def update(self, arena: Arena) -> None:
        """Merge one snapshot. Visits are counted once per turn, standing still counts too."""
        if arena.round_id != self.round_id:
            self.reset(arena.round_id)
        self.size = arena.size
        seen = arena.cells | arena.evacuation_cells | {m.position for m in arena.mice}
        new_cells = seen - self.cells
        new_walls = arena.walls - self.walls
        self.cells |= new_cells
        self.walls |= new_walls
        self.exits |= arena.evacuation_cells
        self.trail |= {m.position for m in arena.mice if m.position not in self.traps}
        self._refresh_frontier(new_cells | new_walls)
        if arena.turn_no > self.last_turn:
            self.last_turn = arena.turn_no
            for mouse in arena.mice:
                self.visits[mouse.position] += 1

    def in_bounds(self, point: Point) -> bool:
        return 0 <= point[0] < self.size[0] and 0 <= point[1] < self.size[1]

    def is_known(self, point: Point) -> bool:
        return point in self.cells or point in self.walls

    def is_walkable(self, point: Point) -> bool:
        return point in self.cells and point not in self.walls

    def mark_wall(self, point: Point) -> None:
        """Record a cell the server refused to enter (a move was cut by a wall)."""
        self.cells.discard(point)
        self.frontier.discard(point)
        if point in self.walls:
            return
        self.walls.add(point)
        self._refresh_frontier([point])

    def mark_walkable(self, point: Point) -> None:
        """Record a cell a mouse has actually entered (it may never have been in sight)."""
        if point in self.walls or point in self.cells:
            return
        self.cells.add(point)
        self._refresh_frontier([point])

    def mark_trap(self, point: Point, turn: int) -> None:
        """Remember a hatch or teleport entrance and the turn it last fired."""
        self.traps[point] = turn
        self.trail.discard(point)

    def mark_trail(self, point: Point) -> None:
        """Record a cell a mouse entered without setting off a trap."""
        if point not in self.traps:
            self.trail.add(point)

    def _is_frontier(self, point: Point) -> bool:
        return self.is_walkable(point) and any(
            self.in_bounds(n) and not self.is_known(n) for n in neighbours(point)
        )

    def _refresh_frontier(self, touched: Iterable[Point]) -> None:
        checked: set[Point] = set()
        for point in touched:
            for candidate in (point, *neighbours(point)):
                if candidate in checked:
                    continue
                checked.add(candidate)
                if self._is_frontier(candidate):
                    self.frontier.add(candidate)
                else:
                    self.frontier.discard(candidate)

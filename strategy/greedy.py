"""Evacuation, coin collection and exploration on top of the shared WorldMap."""

import logging
import math
from collections import Counter
from collections.abc import Sequence
from typing import Any

from models.arena import Arena, Mouse, MoveResult
from models.geometry import Point, manhattan, neighbours
from models.world import WorldMap
from strategy.balls import BALL_SPEED, ball_sweeps
from strategy.pathing import (
    DistanceField,
    descend,
    distance_field,
    escape_path,
    trim_end,
)

log = logging.getLogger(__name__)

IDLE_LOG_EVERY = 10  # turns between idle summaries
COIN_RANGE = 16  # steps; farther coins are ignored
COIN_CAPACITY = 5
BELT_BONUS = 2
TRAP_SAFE_TURNS = 4  # the server disables a fired trap for 5 more turns; keep a margin of one
CUT_REASONS = frozenset({"wall", "spawn"})  # the server cut the path before this cell
INWARD_SLACK = 60  # frontier cells this close to the most central one are explored first
HEAL_AT_OR_BELOW_HP = 50  # a hatch kills at 50 HP or less (docs: max HP is 100)
TAU = 2 * math.pi
SECTOR_SPREAD = TAU / 3  # total angle the squad fans out over, around the spawn direction
SECTOR_OVERLAP = 1.5  # neighbouring wedges overlap, so a wedge is rarely empty


class CoinEvacuationStrategy:
    """Go to the exit when known, else take nearby coins, else explore the frontier."""

    def __init__(self) -> None:
        self.world = WorldMap()
        self._sent: dict[str, list[Point]] = {}
        self._round_id: str | None = None
        self._slots: dict[str, int] = {}
        self._anchor: float | None = None  # spawn direction of the current sortie

    def decide(self, state: Arena) -> dict[str, Any] | None:
        world = self.world
        world.update(state)
        self._learn_from_moves(state)
        if not state.mice:
            self._anchor = None
            return None
        self._track_squad(state)

        danger = ball_danger(world, state) | active_traps(world, state.turn_no)
        exit_field = distance_field(world, world.exits, blocked=danger)
        coin_field = distance_field(world, state.coins, blocked=danger, max_dist=COIN_RANGE)
        explore = _ExploreFields(world, danger, self._anchor, len(self._slots))
        occupied = {mouse.position for mouse in state.mice}
        occupied |= {enemy.unit.position for enemy in state.enemies}
        reserved: set[Point] = set()
        commands: list[dict[str, Any]] = []
        sent: dict[str, list[Point]] = {}
        idle: dict[str, str] = {}

        for mouse in sorted(state.mice, key=lambda m: m.id):
            if _should_heal(mouse, danger, world):
                commands.append({"id": mouse.id, "heal": 1})
                continue
            forbidden = (occupied - {mouse.position}) | reserved | set(world.traps)
            slot = self._slots[mouse.id]
            path = _plan(world, mouse, slot, danger, forbidden, exit_field, coin_field, explore)
            if not path:
                idle[mouse.id] = _idle_reason(world, mouse, danger)
                continue
            reserved.add(path[-1])
            commands.append({"id": mouse.id, "path": [list(point) for point in path]})
            sent[mouse.id] = path
        self._sent = sent

        if idle and state.turn_no % IDLE_LOG_EVERY == 0:
            log.info(
                "turn %d: %d/%d mice idle: %s",
                state.turn_no,
                len(idle),
                len(state.mice),
                dict(Counter(idle.values())),
            )

        if not commands:
            return None
        return {"roundId": state.round_id, "turnNo": state.turn_no, "mice": commands}

    def _track_squad(self, state: Arena) -> None:
        """Keep stable exploration slots and the spawn direction of the current sortie."""
        if state.round_id != self._round_id:
            self._round_id = state.round_id
            self._slots.clear()
            self._anchor = None
        for mouse in sorted(state.mice, key=lambda m: m.id):
            self._slots.setdefault(mouse.id, len(self._slots))
        if self._anchor is None:
            self._anchor = _squad_angle(state.mice, _center(self.world))

    def _learn_from_moves(self, state: Arena) -> None:
        """Learn walls and traps from the last turn's results (moves[] is for turn - 1)."""
        fired = state.turn_no - 1
        for move in state.moves:
            path = self._sent.get(move.mouse_id)
            if path:
                self._learn_entered(move, path)
            if move.reason in CUT_REASONS:
                cut = move.action == "move" and path and move.requested == len(path)
                if cut and move.steps < len(path):
                    self.world.mark_wall(path[move.steps])
            elif move.reason == "trap":
                if not _near_ball(state, move.position):
                    self.world.mark_trap(move.position, fired)
            elif move.reason == "teleport" and path and 0 < move.steps <= len(path):
                self.world.mark_trap(path[move.steps - 1], fired)

    def _learn_entered(self, move: MoveResult, path: list[Point]) -> None:
        """Cells the server says were entered are walkable, even if never seen."""
        if move.action != "move" or move.steps <= 0 or move.requested != len(path):
            return
        if move.reason not in (None, "collision", *CUT_REASONS):
            return
        entered = path[: move.steps]
        if move.position != entered[-1]:
            return
        for cell in entered:
            self.world.mark_walkable(cell)


def ball_danger(world: WorldMap, state: Arena) -> set[Point]:
    """Cells that visible rolling balls touch during the coming turn."""

    def is_wall(cell: Point) -> bool:
        return not world.in_bounds(cell) or cell in world.walls

    danger: set[Point] = set()
    for ball in state.balls:
        danger |= ball_sweeps(ball, is_wall)[0]
    return danger


def active_traps(world: WorldMap, turn: int) -> set[Point]:
    """Known trap cells that may fire for a mouse moving during `turn`."""
    return {cell for cell, fired in world.traps.items() if turn > fired + TRAP_SAFE_TURNS}


def _near_ball(state: Arena, cell: Point) -> bool:
    """A ball kill also reports reason=trap, so ignore reports next to a visible ball."""
    return any(manhattan(ball.position, cell) <= BALL_SPEED + 2 for ball in state.balls)


def _coin_capacity(mouse: Mouse) -> int:
    return COIN_CAPACITY + (BELT_BONUS if mouse.equipment.belt else 0)


def _should_heal(mouse: Mouse, danger: set[Point], world: WorldMap) -> bool:
    """Eat one cheese when one more hit would kill, unless the mouse must flee first."""
    if mouse.hp > HEAL_AT_OR_BELOW_HP or mouse.pocket.cheese <= 0:
        return False
    return mouse.position not in danger and mouse.position not in world.traps


def _center(world: WorldMap) -> Point:
    return (world.size[0] // 2, world.size[1] // 2)


def _angle(point: Point, center: Point) -> float:
    return math.atan2(point[1] - center[1], point[0] - center[0])


def _angular_gap(a: float, b: float) -> float:
    """Smallest absolute difference of two angles, in [0, pi]."""
    gap = abs(a - b) % TAU
    return min(gap, TAU - gap)


def _squad_angle(mice: Sequence[Mouse], center: Point) -> float:
    """Direction of the squad centroid as seen from the map center."""
    x = sum(mouse.position[0] for mouse in mice) / len(mice)
    y = sum(mouse.position[1] for mouse in mice) / len(mice)
    return math.atan2(y - center[1], x - center[0])


class _ExploreFields:
    """Frontier distance fields, built lazily once per tick and shared by all mice.

    Each mouse slot has a wedge around the spawn direction; the wedge field comes first,
    then the shared inward-frontier and any-frontier fields.
    """

    def __init__(
        self, world: WorldMap, danger: set[Point], anchor: float | None, slot_count: int
    ) -> None:
        self._world = world
        self._danger = danger
        self._anchor = anchor
        self._slot_count = max(slot_count, 1)
        self._center = _center(world)
        self._frontier = list(world.frontier)
        self._wedges: dict[int, DistanceField] = {}
        self._shared: list[DistanceField] | None = None

    def fields_for(self, slot: int) -> list[DistanceField]:
        if slot not in self._wedges:
            self._wedges[slot] = self._build_wedge(slot)
        wedge = self._wedges[slot]
        return ([wedge] if wedge else []) + self._shared_fields()

    def _build_wedge(self, slot: int) -> DistanceField:
        if SECTOR_SPREAD <= 0 or self._anchor is None or not self._frontier:
            return {}
        step = SECTOR_SPREAD / self._slot_count
        target = self._anchor + (slot - (self._slot_count - 1) / 2) * step
        half = step * SECTOR_OVERLAP / 2
        goals = [
            cell
            for cell in self._frontier
            if _angular_gap(_angle(cell, self._center), target) <= half
        ]
        return self._inward_field(goals)

    def _shared_fields(self) -> list[DistanceField]:
        if self._shared is None:
            if self._frontier:
                self._shared = [
                    self._inward_field(self._frontier),
                    distance_field(self._world, self._frontier, blocked=self._danger),
                ]
            else:
                self._shared = []
        return self._shared

    def _inward_field(self, goals: list[Point]) -> DistanceField:
        if not goals:
            return {}
        best = min(manhattan(cell, self._center) for cell in goals)
        inward = [c for c in goals if manhattan(c, self._center) <= best + INWARD_SLACK]
        return distance_field(self._world, inward, blocked=self._danger)


def _explore(
    world: WorldMap,
    mouse: Mouse,
    slot: int,
    danger: set[Point],
    forbidden: set[Point],
    explore: _ExploreFields,
) -> list[Point]:
    if mouse.position in world.frontier:
        return _probe(world, mouse, danger, forbidden)
    for field in explore.fields_for(slot):
        path = descend(world, field, mouse.position, mouse.speed, forbidden_end=forbidden)
        if path:
            return path
    return []


def _idle_reason(world: WorldMap, mouse: Mouse, danger: set[Point]) -> str:
    """Why a mouse got no command; used for diagnostics only."""
    if mouse.position in danger:
        return "in ball lane, no way out"
    if not world.frontier:
        return "no frontier"
    if mouse.position in world.frontier:
        return "probe blocked"
    return "no route or end cell taken"


def _plan(
    world: WorldMap,
    mouse: Mouse,
    slot: int,
    danger: set[Point],
    forbidden: set[Point],
    exit_field: DistanceField,
    coin_field: DistanceField,
    explore: _ExploreFields,
) -> list[Point]:
    traps = set(world.traps)
    if mouse.position in danger or mouse.position in traps:
        return escape_path(
            world, mouse.position, danger | traps, mouse.speed, forbidden_end=forbidden
        )
    fields = [exit_field]
    if mouse.pocket.coins < _coin_capacity(mouse):
        fields.append(coin_field)
    for field in fields:
        path = descend(world, field, mouse.position, mouse.speed, forbidden_end=forbidden)
        if path:
            return path
    return _explore(world, mouse, slot, danger, forbidden, explore)


def _probe(world: WorldMap, mouse: Mouse, danger: set[Point], forbidden: set[Point]) -> list[Point]:
    """Step from a frontier cell into unknown territory in a straight line."""
    center = _center(world)
    options = [
        cell
        for cell in neighbours(mouse.position)
        if world.in_bounds(cell) and not world.is_known(cell)
    ]
    if not options:
        return []
    target = min(options, key=lambda cell: (manhattan(cell, center), cell))
    dx, dy = target[0] - mouse.position[0], target[1] - mouse.position[1]
    path: list[Point] = []
    cell = mouse.position
    for _ in range(mouse.speed):
        cell = (cell[0] + dx, cell[1] + dy)
        if not world.in_bounds(cell) or cell in world.walls or cell in danger:
            break
        path.append(cell)
    return trim_end(path, forbidden)

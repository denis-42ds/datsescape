"""Evacuation, coin collection and exploration on top of the shared WorldMap."""

import logging
from collections import Counter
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
CLAIM_RADIUS = 6  # frontier cells this close to another mouse's target are left to it
FRONTIER_RANGE = 80  # first search radius; unlimited only when nothing is found
TRAP_SAFE_TURNS = 4  # the server disables a fired trap for 5 more turns; keep a margin of one
CUT_REASONS = frozenset({"wall", "spawn"})  # the server cut the path before this cell
INWARD_SLACK = 60  # frontier cells this close to the most central one are explored first


class CoinEvacuationStrategy:
    """Go to the exit when known, else take nearby coins, else explore the frontier."""

    def __init__(self) -> None:
        self.world = WorldMap()
        self._sent: dict[str, list[Point]] = {}

    def decide(self, state: Arena) -> dict[str, Any] | None:
        world = self.world
        world.update(state)
        self._learn_from_moves(state)
        if not state.mice:
            return None

        danger = ball_danger(world, state) | active_traps(world, state.turn_no)
        exit_field = distance_field(world, world.exits, blocked=danger)
        coin_field = distance_field(world, state.coins, blocked=danger, max_dist=COIN_RANGE)
        occupied = {mouse.position for mouse in state.mice}
        occupied |= {enemy.unit.position for enemy in state.enemies}
        reserved: set[Point] = set()
        claimed: list[Point] = []
        commands: list[dict[str, Any]] = []
        sent: dict[str, list[Point]] = {}
        idle: dict[str, str] = {}

        for mouse in sorted(state.mice, key=lambda m: m.id):
            forbidden = (occupied - {mouse.position}) | reserved | set(world.traps)
            path = _plan(world, mouse, danger, forbidden, exit_field, coin_field, claimed)
            if not path:
                idle[mouse.id] = _idle_reason(world, mouse, danger, claimed)
                continue
            reserved.add(path[-1])
            claimed.append(path[-1])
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


def _plan(
    world: WorldMap,
    mouse: Mouse,
    danger: set[Point],
    forbidden: set[Point],
    exit_field: DistanceField,
    coin_field: DistanceField,
    claimed: list[Point],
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
    return _explore(world, mouse, danger, forbidden, claimed)


def _explore(
    world: WorldMap,
    mouse: Mouse,
    danger: set[Point],
    forbidden: set[Point],
    claimed: list[Point],
) -> list[Point]:
    if mouse.position in world.frontier:
        return _probe(world, mouse, danger, forbidden)
    center = (world.size[0] // 2, world.size[1] // 2)
    free = [
        cell
        for cell in world.frontier
        if all(manhattan(cell, target) > CLAIM_RADIUS for target in claimed)
    ]
    for goals in _goal_tiers(free, list(world.frontier), center):
        path = _route(world, mouse, goals, danger, forbidden)
        if path:
            return path
    return []


def _goal_tiers(free: list[Point], everything: list[Point], center: Point) -> list[list[Point]]:
    """Goal sets from most to least wanted: inward free cells, free cells, any frontier cell."""
    tiers: list[list[Point]] = []
    if free:
        best = min(manhattan(cell, center) for cell in free)
        inward = [cell for cell in free if manhattan(cell, center) <= best + INWARD_SLACK]
        tiers.append(inward)
        if len(inward) < len(free):
            tiers.append(free)
    if len(everything) > len(free):
        tiers.append(everything)
    return tiers


def _route(
    world: WorldMap,
    mouse: Mouse,
    goals: list[Point],
    danger: set[Point],
    forbidden: set[Point],
) -> list[Point]:
    for limit in (FRONTIER_RANGE, None):
        field = distance_field(world, goals, blocked=danger, max_dist=limit)
        if mouse.position in field:
            return descend(world, field, mouse.position, mouse.speed, forbidden_end=forbidden)
    return []


def _idle_reason(world: WorldMap, mouse: Mouse, danger: set[Point], claimed: list[Point]) -> str:
    """Why a mouse got no command; used for diagnostics only."""
    if mouse.position in danger:
        return "in ball lane, no way out"
    if not world.frontier:
        return "no frontier"
    if mouse.position in world.frontier:
        return "probe blocked"
    free = [c for c in world.frontier if all(manhattan(c, t) > CLAIM_RADIUS for t in claimed)]
    if not free:
        return "all frontier claimed"
    return "no route or end cell taken"


def _probe(world: WorldMap, mouse: Mouse, danger: set[Point], forbidden: set[Point]) -> list[Point]:
    """Step from a frontier cell into unknown territory in a straight line."""
    center = (world.size[0] // 2, world.size[1] // 2)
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

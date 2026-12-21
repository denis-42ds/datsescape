"""Evacuation, coin collection and exploration on top of the shared WorldMap."""

import logging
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
HEAL_AT_OR_BELOW_HP = 50  # a hatch kills at 50 HP or less (docs: max HP is 100)
FOLLOW_GAP = 6  # followers stay this many trail steps behind the scout
FOLLOW_PATIENCE = 3  # turns a follower waits for a trail route before exploring on its own
SPAWN_SOLO_TURNS = 12  # everyone explores on their own right after a sortie begins


class CoinEvacuationStrategy:
    """One scout explores the nearest frontier; the others follow its safe trail."""

    def __init__(self) -> None:
        self.world = WorldMap()
        self._sent: dict[str, list[Point]] = {}
        self._scout: str | None = None
        self._lost: dict[str, int] = {}  # consecutive turns a follower had no trail route
        self._sortie_start: int | None = None

    def decide(self, state: Arena) -> dict[str, Any] | None:
        world = self.world
        world.update(state)
        self._learn_from_moves(state)
        if not state.mice:
            self._sortie_start = None
            return None
        if self._sortie_start is None:
            self._sortie_start = state.turn_no
        solo = state.turn_no - self._sortie_start < SPAWN_SOLO_TURNS
        scout = self._pick_scout(state.mice)

        danger = ball_danger(world, state) | active_traps(world, state.turn_no)
        exit_field = distance_field(world, world.exits, blocked=danger)
        coin_field = distance_field(world, state.coins, blocked=danger, max_dist=COIN_RANGE)
        frontier_field = distance_field(world, world.frontier, blocked=danger)
        trail_field: DistanceField = {}
        if len(state.mice) > 1:
            trail_field = distance_field(
                world,
                [scout.position],
                blocked=danger - {scout.position},
                allowed=world.trail,
            )
        occupied = {mouse.position for mouse in state.mice}
        occupied |= {enemy.unit.position for enemy in state.enemies}
        reserved: set[Point] = set()
        commands: list[dict[str, Any]] = []
        sent: dict[str, list[Point]] = {}
        idle: dict[str, str] = {}

        for mouse in sorted(state.mice, key=lambda m: (m.id != scout.id, m.id)):
            if _should_heal(mouse, danger, world):
                commands.append({"id": mouse.id, "heal": 1})
                continue
            forbidden = (occupied - {mouse.position}) | reserved | set(world.traps)
            if solo or mouse.id == scout.id:
                path = _plan(
                    world, mouse, danger, forbidden, exit_field, coin_field, frontier_field
                )
                if not path:
                    idle[mouse.id] = _idle_reason(world, mouse, danger)
            else:
                path = self._follow(
                    world,
                    mouse,
                    danger,
                    forbidden,
                    exit_field,
                    coin_field,
                    frontier_field,
                    trail_field,
                )
            if not path and solo:
                blocked_cells = danger | set(world.traps)
                path = _blind_step(world, mouse, state.turn_no, blocked_cells, forbidden)
            if not path:
                continue
            reserved.add(path[-1])
            commands.append({"id": mouse.id, "path": [list(point) for point in path]})
            sent[mouse.id] = path
        self._sent = sent

        if idle and state.turn_no % IDLE_LOG_EVERY == 0:
            log.info(
                "turn %d: scout idle: %s",
                state.turn_no,
                dict(Counter(idle.values())),
            )

        if not commands:
            return None
        return {"roundId": state.round_id, "turnNo": state.turn_no, "mice": commands}

    def _pick_scout(self, mice: Sequence[Mouse]) -> Mouse:
        """Keep the current scout while alive; else the best equipped, healthiest mouse."""
        for mouse in mice:
            if mouse.id == self._scout:
                return mouse
        best = min(
            mice,
            key=lambda m: (-int(m.equipment.cap), -m.pocket.cheese, -m.hp, m.id),
        )
        self._scout = best.id
        log.info("scout is now %s", best.id)
        return best

    def _follow(
        self,
        world: WorldMap,
        mouse: Mouse,
        danger: set[Point],
        forbidden: set[Point],
        exit_field: DistanceField,
        coin_field: DistanceField,
        frontier_field: DistanceField,
        trail_field: DistanceField,
    ) -> list[Point]:
        """Walk the scout's safe trail, FOLLOW_GAP steps behind it; explore if cut off."""
        traps = set(world.traps)
        if mouse.position in danger or mouse.position in traps:
            return escape_path(
                world, mouse.position, danger | traps, mouse.speed, forbidden_end=forbidden
            )
        path = descend(world, exit_field, mouse.position, mouse.speed, forbidden_end=forbidden)
        if path:
            return path
        if mouse.position in trail_field:
            self._lost[mouse.id] = 0
            if trail_field[mouse.position] <= FOLLOW_GAP:
                return []
            path = descend(world, trail_field, mouse.position, mouse.speed, forbidden_end=forbidden)
            return _stop_at_gap(path, trail_field)
        lost = self._lost.get(mouse.id, 0) + 1
        self._lost[mouse.id] = lost
        if lost <= FOLLOW_PATIENCE:
            return []
        return _plan(world, mouse, danger, forbidden, exit_field, coin_field, frontier_field)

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
        """Cells the server says were entered are walkable and on the safe trail."""
        if move.action != "move" or move.steps <= 0 or move.requested != len(path):
            return
        if move.reason not in (None, "collision", *CUT_REASONS):
            return
        entered = path[: move.steps]
        if move.position != entered[-1]:
            return
        for cell in entered:
            self.world.mark_walkable(cell)
            self.world.mark_trail(cell)


def _stop_at_gap(path: list[Point], trail_field: DistanceField) -> list[Point]:
    """Cut the path so it does not end closer to the scout than FOLLOW_GAP."""
    trimmed = list(path)
    while trimmed and trail_field[trimmed[-1]] < FOLLOW_GAP:
        trimmed.pop()
    return trimmed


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


def _explore(
    world: WorldMap,
    mouse: Mouse,
    danger: set[Point],
    forbidden: set[Point],
    frontier_field: DistanceField,
) -> list[Point]:
    """Probe from a frontier cell, otherwise walk to the nearest frontier by path."""
    if mouse.position in world.frontier:
        return _probe(world, mouse, danger, forbidden)
    return descend(world, frontier_field, mouse.position, mouse.speed, forbidden_end=forbidden)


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
    danger: set[Point],
    forbidden: set[Point],
    exit_field: DistanceField,
    coin_field: DistanceField,
    frontier_field: DistanceField,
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
    return _explore(world, mouse, danger, forbidden, frontier_field)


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


def _blind_step(
    world: WorldMap, mouse: Mouse, turn: int, danger: set[Point], forbidden: set[Point]
) -> list[Point]:
    """
    Last resort at spawn: walk a straight line into unknown cells; the server cuts it at walls.
    """
    order = ((0, 1), (-1, 0), (1, 0), (0, -1))
    start = (turn + sum(map(ord, mouse.id))) % len(order)
    for offset in range(len(order)):
        dx, dy = order[(start + offset) % len(order)]
        path: list[Point] = []
        cell = mouse.position
        for _ in range(mouse.speed):
            cell = (cell[0] + dx, cell[1] + dy)
            if not world.in_bounds(cell) or cell in world.walls or cell in danger:
                break
            path.append(cell)
        path = trim_end(path, forbidden)
        if path:
            return path
    return []

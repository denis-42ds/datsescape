"""Typed view of GET /api/arena. Unknown fields are ignored, omitted lists are empty."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from models.base import ParseError, as_mapping, get_field, get_optional
from models.geometry import Point


@dataclass(frozen=True)
class Pocket:
    coins: int = 0
    cheese: int = 0


@dataclass(frozen=True)
class Equipment:
    """True means the item is worn in that slot."""

    cap: bool = False
    armor: bool = False
    boots: bool = False
    belt: bool = False


@dataclass(frozen=True)
class Mouse:
    id: str
    position: Point
    facing: str
    hp: int
    speed: int
    immunity_turns: int
    dash_cooldown: int
    pocket: Pocket
    equipment: Equipment


@dataclass(frozen=True)
class Enemy:
    unit: Mouse
    team_id: str
    seen_by: tuple[str, ...]
    walked: tuple[Point, ...]


@dataclass(frozen=True)
class Bag:
    position: Point
    coins: int
    cheese: int
    boots: int
    belt: int
    armor: int
    cap: int


@dataclass(frozen=True)
class Ball:
    position: Point
    facing: str


@dataclass(frozen=True)
class MoveResult:
    mouse_id: str
    action: str
    requested: int
    steps: int
    completed: bool
    alive: bool
    position: Point
    facing: str
    reason: str | None


@dataclass(frozen=True)
class Arena:
    round_id: str
    turn_no: int
    next_turn_in: float
    size: Point
    mice: tuple[Mouse, ...]
    enemies: tuple[Enemy, ...]
    walls: frozenset[Point]
    cells: frozenset[Point]
    coins: tuple[Point, ...]
    cheese: tuple[Point, ...]
    bags: tuple[Bag, ...]
    balls: tuple[Ball, ...]
    evacuation_cells: frozenset[Point]
    moves: tuple[MoveResult, ...]


def parse_point(value: Any, where: str) -> Point:
    """Parse `[x, y]` with integer coordinates."""
    if not isinstance(value, list | tuple) or len(value) != 2:
        raise ParseError(f"{where}: expected [x, y], got {value!r}")
    x, y = value
    if not all(isinstance(c, int) and not isinstance(c, bool) for c in (x, y)):
        raise ParseError(f"{where}: coordinates must be integers, got {value!r}")
    return (x, y)


def _items(data: Mapping[str, Any], key: str, where: str) -> list[Any]:
    value = get_optional(data, key, list, None, where)
    return [] if value is None else value


def _mappings(data: Mapping[str, Any], key: str, where: str) -> list[tuple[str, Mapping[str, Any]]]:
    return [
        (f"{where}.{key}[{i}]", as_mapping(item, f"{where}.{key}[{i}]"))
        for i, item in enumerate(_items(data, key, where))
    ]


def _points(data: Mapping[str, Any], key: str, where: str) -> tuple[Point, ...]:
    return tuple(
        parse_point(item, f"{where}.{key}[{i}]") for i, item in enumerate(_items(data, key, where))
    )


def _int(data: Mapping[str, Any], key: str, where: str, default: int = 0) -> int:
    value = get_optional(data, key, int, default, where)
    return default if value is None else value


def _parse_pocket(data: Mapping[str, Any], where: str) -> Pocket:
    raw = data.get("pocket")
    if raw is None:
        return Pocket()
    box = as_mapping(raw, f"{where}.pocket")
    return Pocket(coins=_int(box, "coins", where), cheese=_int(box, "cheese", where))


def _parse_equipment(data: Mapping[str, Any], where: str) -> Equipment:
    raw = data.get("equipment")
    if raw is None:
        return Equipment()
    box = as_mapping(raw, f"{where}.equipment")
    return Equipment(
        cap=_int(box, "cap", where) > 0,
        armor=_int(box, "armor", where) > 0,
        boots=_int(box, "boots", where) > 0,
        belt=_int(box, "belt", where) > 0,
    )


def parse_mouse(data: Mapping[str, Any], where: str) -> Mouse:
    return Mouse(
        id=get_field(data, "id", str, where),
        position=parse_point(get_field(data, "position", list, where), f"{where}.position"),
        facing=get_field(data, "facing", str, where),
        hp=get_field(data, "hp", int, where),
        speed=get_field(data, "speed", int, where),
        immunity_turns=_int(data, "immunityTurns", where),
        dash_cooldown=_int(data, "dashCooldown", where),
        pocket=_parse_pocket(data, where),
        equipment=_parse_equipment(data, where),
    )


def parse_enemy(data: Mapping[str, Any], where: str) -> Enemy:
    seen_by = _items(data, "seenBy", where)
    if not all(isinstance(item, str) for item in seen_by):
        raise ParseError(f"{where}.seenBy: expected strings, got {seen_by!r}")
    return Enemy(
        unit=parse_mouse(data, where),
        team_id=get_field(data, "teamId", str, where),
        seen_by=tuple(seen_by),
        walked=_points(data, "walked", where),
    )


def parse_bag(data: Mapping[str, Any], where: str) -> Bag:
    return Bag(
        position=parse_point(get_field(data, "position", list, where), f"{where}.position"),
        coins=_int(data, "coins", where),
        cheese=_int(data, "cheese", where),
        boots=_int(data, "boots", where),
        belt=_int(data, "belt", where),
        armor=_int(data, "armor", where),
        cap=_int(data, "cap", where),
    )


def parse_ball(data: Mapping[str, Any], where: str) -> Ball:
    return Ball(
        position=parse_point(get_field(data, "position", list, where), f"{where}.position"),
        facing=get_optional(data, "facing", str, "", where) or "",
    )


def parse_move_result(data: Mapping[str, Any], where: str) -> MoveResult:
    return MoveResult(
        mouse_id=get_field(data, "mouseId", str, where),
        action=get_field(data, "action", str, where),
        requested=get_field(data, "requested", int, where),
        steps=get_field(data, "steps", int, where),
        completed=get_field(data, "completed", bool, where),
        alive=get_field(data, "alive", bool, where),
        position=parse_point(get_field(data, "position", list, where), f"{where}.position"),
        facing=get_field(data, "facing", str, where),
        reason=get_optional(data, "reason", str, None, where),
    )


def parse_arena(body: Any) -> Arena:
    """Parse a GET /api/arena body; raises ParseError on a malformed response."""
    where = "arena"
    data = as_mapping(body, where)
    return Arena(
        round_id=get_field(data, "roundId", str, where),
        turn_no=get_field(data, "turnNo", int, where),
        next_turn_in=get_field(data, "nextTurnIn", float, where),
        size=parse_point(get_field(data, "size", list, where), f"{where}.size"),
        mice=tuple(parse_mouse(m, w) for w, m in _mappings(data, "mice", where)),
        enemies=tuple(parse_enemy(m, w) for w, m in _mappings(data, "enemy", where)),
        walls=frozenset(_points(data, "walls", where)),
        cells=frozenset(_points(data, "cells", where)),
        coins=_points(data, "coins", where),
        cheese=_points(data, "cheese", where),
        bags=tuple(parse_bag(m, w) for w, m in _mappings(data, "bags", where)),
        balls=tuple(
            parse_ball(m, w)
            for w, m in _mappings(data, "traps", where)
            if m.get("type", "ball") == "ball"
        ),
        evacuation_cells=frozenset(_points(data, "evacuationCells", where)),
        moves=tuple(parse_move_result(m, w) for w, m in _mappings(data, "moves", where)),
    )

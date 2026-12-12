import json
from pathlib import Path
from typing import Any

import pytest

from models.arena import Ball, Equipment, Pocket, parse_arena
from models.base import ParseError

FIXTURE = Path(__file__).parent / "fixtures" / "arena_sample.json"


def _load() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _minimal(**extra: Any) -> dict[str, Any]:
    return {"roundId": "r-1", "turnNo": 7, "nextTurnIn": 1.5, "size": [10, 12], **extra}


def test_sample_header() -> None:
    arena = parse_arena(_load())
    assert arena.round_id == "18564-53787c"
    assert arena.turn_no == 540
    assert arena.next_turn_in == pytest.approx(1.124)
    assert arena.size == (823, 823)


def test_sample_mice() -> None:
    arena = parse_arena(_load())
    assert len(arena.mice) == 7
    first = arena.mice[0]
    assert (first.id, first.position, first.facing) == (
        "fe8c644d-fb77-48cc-a9ec-abe73e016e9b",
        (29, 300),
        "up",
    )
    assert (first.hp, first.speed, first.dash_cooldown, first.immunity_turns) == (100, 8, 0, 0)
    assert first.pocket == Pocket()
    assert first.equipment == Equipment()


def test_sample_enemy() -> None:
    enemy = parse_arena(_load()).enemies[0]
    assert enemy.team_id == "0e220fc666666e7fdfe6e944e4abed4b"
    assert enemy.seen_by == ("966cc36b-9f35-4cb0-b885-fb21b3d4e78a",)
    assert enemy.walked == ((31, 307), (31, 306), (31, 305), (31, 304))
    assert enemy.unit.position == (31, 304)
    assert enemy.unit.dash_cooldown == 3


def test_sample_moves_keep_the_reason_only_when_present() -> None:
    results = {m.mouse_id: m for m in parse_arena(_load()).moves}
    invalid = results["fe8c644d-fb77-48cc-a9ec-abe73e016e9b"]
    assert (invalid.reason, invalid.completed, invalid.steps, invalid.requested) == (
        "invalid",
        False,
        0,
        1,
    )
    done = results["48b540f5-9e64-4afb-829e-2813a3051f78"]
    assert done.reason is None
    assert done.completed
    assert done.position == (27, 298)


def test_sample_map_and_omitted_sections() -> None:
    arena = parse_arena(_load())
    assert (39, 291) in arena.walls
    assert (38, 292) in arena.cells
    assert arena.coins == arena.cheese == arena.bags == arena.balls == ()
    assert arena.evacuation_cells == frozenset()


def test_arena_without_mice_is_valid() -> None:
    arena = parse_arena(_minimal())
    assert arena.mice == ()
    assert arena.enemies == ()
    assert arena.moves == ()


def test_optional_sections_are_parsed() -> None:
    body = _minimal(
        coins=[[1, 2]],
        cheese=[[3, 4], [5, 6]],
        bags=[{"position": [18, 9], "cap": 1}],
        traps=[
            {"type": "ball", "position": [5, 5], "facing": "left"},
            {"type": "spikes", "position": [6, 6]},
        ],
        evacuationCells=[[1, 1], [1, 2]],
    )
    arena = parse_arena(body)
    assert arena.coins == ((1, 2),)
    assert arena.cheese == ((3, 4), (5, 6))
    assert arena.bags[0].position == (18, 9)
    assert (arena.bags[0].cap, arena.bags[0].coins) == (1, 0)
    assert arena.balls == (Ball((5, 5), "left"),)
    assert arena.evacuation_cells == frozenset({(1, 1), (1, 2)})


def test_unknown_fields_are_ignored() -> None:
    body = _load()
    body["futureField"] = {"x": 1}
    body["mice"][0]["extra"] = True
    assert len(parse_arena(body).mice) == 7


@pytest.mark.parametrize("key", ["roundId", "turnNo", "nextTurnIn", "size"])
def test_missing_required_fields_raise(key: str) -> None:
    body = _minimal()
    del body[key]
    with pytest.raises(ParseError, match=f"missing field '{key}'"):
        parse_arena(body)


def test_mouse_without_hp_raises() -> None:
    body = _minimal(mice=[{"id": "a", "position": [1, 1], "facing": "up", "speed": 8}])
    with pytest.raises(ParseError, match="missing field 'hp'"):
        parse_arena(body)


@pytest.mark.parametrize(
    "body",
    [
        [],
        _minimal(walls=[[1, 2, 3]]),
        _minimal(walls=[[True, 2]]),
        _minimal(walls=[["1", 2]]),
        _minimal(mice="oops"),
        _minimal(enemy=[{"id": "e", "position": [1, 1], "facing": "up", "hp": 1, "speed": 8}]),
    ],
)
def test_malformed_bodies_raise(body: Any) -> None:
    with pytest.raises(ParseError):
        parse_arena(body)

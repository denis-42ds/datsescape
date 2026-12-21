import dataclasses
import logging
from typing import Any

import pytest

from models.arena import Arena, Ball, Equipment, Mouse, MoveResult, Pocket
from strategy.base import NoopStrategy
from strategy.greedy import CoinEvacuationStrategy
from strategy.pathing import DistanceField

SEALED_ROW = {(x, 1) for x in range(1, 7)}
SEALED_WALLS = {(x, y) for x in range(8) for y in (0, 2)} | {(0, 1), (7, 1)}
ROW = {(x, 1) for x in range(1, 10)}
ROW_WALLS = {(x, y) for x in range(11) for y in (0, 2)} | {(0, 1)}


def test_noop_strategy_returns_no_commands() -> None:
    assert NoopStrategy().decide({"any": "state"}) is None


def make_mouse(
    mouse_id: str,
    position: tuple[int, int],
    *,
    coins: int = 0,
    cheese: int = 0,
    hp: int = 100,
    speed: int = 3,
) -> Mouse:
    return Mouse(
        id=mouse_id,
        position=position,
        facing="right",
        hp=hp,
        speed=speed,
        immunity_turns=0,
        dash_cooldown=0,
        pocket=Pocket(coins=coins, cheese=cheese),
        equipment=Equipment(),
    )


def make_arena(
    mice: tuple[Mouse, ...],
    cells: set[tuple[int, int]],
    *,
    coins: tuple[tuple[int, int], ...] = (),
    exits: set[tuple[int, int]] | None = None,
    walls: set[tuple[int, int]] | None = None,
    balls: tuple[Ball, ...] = (),
    moves: tuple[MoveResult, ...] = (),
    turn_no: int = 10,
) -> Arena:
    return Arena(
        round_id="round-1",
        turn_no=turn_no,
        next_turn_in=1.0,
        size=(10, 10),
        mice=mice,
        enemies=(),
        walls=frozenset(walls or set()),
        cells=frozenset(cells),
        coins=coins,
        cheese=(),
        bags=(),
        balls=balls,
        evacuation_cells=frozenset(exits or set()),
        moves=moves,
    )


def paths(result: dict | None) -> dict[str, list[list[int]]]:
    assert result is not None
    return {cmd["id"]: cmd["path"] for cmd in result["mice"]}


def aged(strategy: CoinEvacuationStrategy) -> CoinEvacuationStrategy:
    """A strategy whose sortie began long ago, so followers act as followers."""
    strategy._sortie_start = -100
    return strategy


def test_collects_nearest_visible_coin() -> None:
    mouse = make_mouse("mouse-1", (1, 1))
    arena = make_arena(
        (mouse,),
        {(1, 1), (2, 1), (3, 1), (1, 2), (1, 3)},
        coins=((3, 1), (1, 3)),
    )

    result = CoinEvacuationStrategy().decide(arena)

    assert result == {
        "roundId": "round-1",
        "turnNo": 10,
        "mice": [{"id": "mouse-1", "path": [[1, 2], [1, 3]]}],
    }


def test_evacuates_mouse_carrying_coins() -> None:
    mouse = make_mouse("mouse-1", (1, 1), coins=2)
    arena = make_arena(
        (mouse,),
        {(1, 1), (2, 1), (3, 1)},
        coins=((2, 1),),
        exits={(3, 1)},
    )

    assert paths(CoinEvacuationStrategy().decide(arena)) == {"mouse-1": [[2, 1], [3, 1]]}


def test_empty_handed_mouse_also_heads_for_a_known_exit() -> None:
    mouse = make_mouse("mouse-1", (1, 1))
    arena = make_arena((mouse,), {(1, 1), (2, 1), (3, 1)}, exits={(3, 1)})

    assert paths(CoinEvacuationStrategy().decide(arena)) == {"mouse-1": [[2, 1], [3, 1]]}


def test_path_does_not_cross_walls() -> None:
    mouse = make_mouse("mouse-1", (1, 1))
    arena = make_arena(
        (mouse,),
        {(1, 1), (2, 1), (3, 1), (1, 2), (2, 2), (3, 2)},
        coins=((3, 1),),
        walls={(2, 1)},
    )

    assert paths(CoinEvacuationStrategy().decide(arena)) == {"mouse-1": [[1, 2], [2, 2], [3, 2]]}


def test_path_is_limited_by_mouse_speed() -> None:
    mouse = make_mouse("mouse-1", (1, 1), speed=2)
    arena = make_arena((mouse,), {(1, 1), (2, 1), (3, 1), (4, 1)}, coins=((4, 1),))

    assert paths(CoinEvacuationStrategy().decide(arena)) == {"mouse-1": [[2, 1], [3, 1]]}


def test_does_not_send_commands_without_mice() -> None:
    assert CoinEvacuationStrategy().decide(make_arena((), set())) is None


def test_probes_unknown_cells_from_a_frontier_cell() -> None:
    mouse = make_mouse("mouse-1", (1, 1))
    arena = make_arena((mouse,), {(1, 1)})

    # Unknown neighbours (1, 2) and (2, 1) tie on distance to the center; (1, 2) sorts first.
    assert paths(CoinEvacuationStrategy().decide(arena)) == {"mouse-1": [[1, 2], [1, 3], [1, 4]]}


def test_explores_even_when_it_does_not_get_closer_to_the_center() -> None:
    mouse = make_mouse("mouse-1", (5, 5))
    arena = make_arena((mouse,), {(5, 5)})

    assert paths(CoinEvacuationStrategy().decide(arena))["mouse-1"]


def test_walks_to_the_only_frontier_cell() -> None:
    row = {(x, 1) for x in range(1, 6)}
    walls = {(x, 0) for x in range(7)} | {(x, 2) for x in range(7)} | {(0, 1)}
    mouse = make_mouse("mouse-1", (1, 1))
    arena = make_arena((mouse,), row, walls=walls)

    assert paths(CoinEvacuationStrategy().decide(arena)) == {"mouse-1": [[2, 1], [3, 1], [4, 1]]}


def test_mice_reserve_different_end_cells() -> None:
    mice = (make_mouse("mouse-1", (1, 1)), make_mouse("mouse-2", (3, 1)))
    arena = make_arena(mice, {(1, 1), (2, 1), (3, 1)}, coins=((2, 1),))

    assert paths(aged(CoinEvacuationStrategy()).decide(arena)) == {"mouse-1": [[2, 1]]}


def test_scout_passes_through_a_follower_but_does_not_stop_on_it() -> None:
    mice = (make_mouse("mouse-1", (1, 1)), make_mouse("mouse-2", (2, 1)))
    arena = make_arena(mice, {(1, 1), (2, 1), (3, 1), (4, 1)}, coins=((4, 1),))

    # mouse-2 is a follower one step behind the scout, inside FOLLOW_GAP, so it waits
    assert paths(aged(CoinEvacuationStrategy()).decide(arena)) == {
        "mouse-1": [[2, 1], [3, 1], [4, 1]],
    }


def test_mouse_in_a_ball_lane_steps_out_of_it() -> None:
    lane = {(5, y) for y in range(10)} | {(6, 4)}
    mouse = make_mouse("mouse-1", (5, 4))
    arena = make_arena((mouse,), lane, balls=(Ball((5, 2), "down"),))

    assert paths(CoinEvacuationStrategy().decide(arena)) == {"mouse-1": [[6, 4]]}


def test_path_avoids_the_ball_sweep() -> None:
    cells = {(x, 5) for x in range(10)} | {(5, y) for y in range(10)}
    mouse = make_mouse("mouse-1", (3, 5))
    arena = make_arena((mouse,), cells, coins=((8, 5),), balls=(Ball((5, 1), "down"),))
    sweep = {(5, y) for y in range(1, 8)}

    result = paths(CoinEvacuationStrategy().decide(arena))

    assert not sweep & {tuple(cell) for cell in result["mouse-1"]}


def test_world_memory_survives_between_turns() -> None:
    strategy = CoinEvacuationStrategy()
    mouse = make_mouse("mouse-1", (1, 1))
    strategy.decide(make_arena((mouse,), {(1, 1), (2, 1)}, exits={(2, 1)}))

    later = make_arena((mouse,), {(1, 1)})  # the exit is out of sight now

    assert paths(strategy.decide(later)) == {"mouse-1": [[2, 1]]}


def test_probe_moves_elsewhere_after_a_wall_cut_the_path() -> None:
    strategy = CoinEvacuationStrategy()
    mouse = make_mouse("mouse-1", (1, 1))
    first = paths(strategy.decide(make_arena((mouse,), {(1, 1)})))
    assert first == {"mouse-1": [[1, 2], [1, 3], [1, 4]]}

    cut = MoveResult("mouse-1", "move", 3, 0, False, True, (1, 1), "right", "wall")
    second = strategy.decide(make_arena((mouse,), {(1, 1)}, moves=(cut,)))

    assert paths(second) == {"mouse-1": [[2, 1], [3, 1], [4, 1]]}


def test_probe_moves_elsewhere_after_a_spawn_entrance_cut_the_path() -> None:
    strategy = CoinEvacuationStrategy()
    mouse = make_mouse("mouse-1", (1, 1))
    first = paths(strategy.decide(make_arena((mouse,), {(1, 1)})))
    assert first == {"mouse-1": [[1, 2], [1, 3], [1, 4]]}

    cut = MoveResult("mouse-1", "move", 3, 0, False, True, (1, 1), "right", "spawn")
    second = strategy.decide(make_arena((mouse,), {(1, 1)}, moves=(cut,)))

    assert paths(second) == {"mouse-1": [[2, 1], [3, 1], [4, 1]]}


def test_idle_mouse_is_reported_with_a_reason(caplog) -> None:
    mouse = make_mouse("mouse-1", (1, 1))
    walls = {(0, 1), (2, 1), (1, 0), (1, 2)}
    arena = make_arena((mouse,), {(1, 1)}, walls=walls)

    with caplog.at_level(logging.INFO, logger="strategy.greedy"):
        assert CoinEvacuationStrategy().decide(arena) is None

    assert "scout idle" in caplog.text
    assert "no frontier" in caplog.text


def trap_move(position: tuple[int, int], reason: str = "trap", steps: int = 1) -> MoveResult:
    return MoveResult("mouse-1", "move", 3, steps, False, True, position, "right", reason)


def test_mouse_leaves_a_hatch_cell_it_fell_into() -> None:
    strategy = CoinEvacuationStrategy()
    mouse = make_mouse("mouse-1", (2, 1))
    arena = make_arena((mouse,), {(1, 1), (2, 1), (3, 1)}, moves=(trap_move((2, 1)),))

    assert paths(strategy.decide(arena)) == {"mouse-1": [[1, 1]]}
    assert strategy.world.traps == {(2, 1): 9}


def test_mouse_never_stops_on_a_known_hatch_cell() -> None:
    mouse = make_mouse("mouse-1", (1, 1))
    arena = make_arena(
        (mouse,), {(1, 1), (2, 1), (3, 1)}, coins=((3, 1),), moves=(trap_move((3, 1)),)
    )

    assert paths(CoinEvacuationStrategy().decide(arena)) == {"mouse-1": [[2, 1]]}


def test_disabled_hatch_can_be_crossed_but_an_active_one_seals_the_corridor() -> None:
    strategy = CoinEvacuationStrategy()
    mouse = make_mouse("mouse-1", (1, 1))
    first = make_arena(
        (mouse,), SEALED_ROW, coins=((6, 1),), walls=SEALED_WALLS, moves=(trap_move((3, 1)),)
    )
    later = make_arena((mouse,), SEALED_ROW, coins=((6, 1),), walls=SEALED_WALLS, turn_no=30)

    assert paths(strategy.decide(first)) == {"mouse-1": [[2, 1], [3, 1], [4, 1]]}
    assert strategy.decide(later) is None


def test_teleport_entrance_is_taken_from_the_sent_path() -> None:
    strategy = CoinEvacuationStrategy()
    mouse = make_mouse("mouse-1", (1, 1))
    row = {(x, 1) for x in range(1, 7)}
    strategy.decide(make_arena((mouse,), row, coins=((6, 1),)))
    jump = trap_move((9, 9), reason="teleport", steps=2)

    strategy.decide(make_arena((mouse,), row, coins=((6, 1),), turn_no=11, moves=(jump,)))

    assert strategy.world.traps == {(3, 1): 10}


def test_trap_report_next_to_a_ball_is_not_recorded() -> None:
    strategy = CoinEvacuationStrategy()
    mouse = make_mouse("mouse-1", (1, 1))
    arena = make_arena(
        (mouse,),
        {(1, 1), (2, 1)},
        balls=(Ball((5, 1), "left"),),
        moves=(trap_move((2, 1)),),
    )

    strategy.decide(arena)

    assert strategy.world.traps == {}


def test_walks_to_the_nearest_frontier_by_path() -> None:
    row = {(x, 5) for x in range(1, 9)}
    walls = {(x, y) for x in range(10) for y in (4, 6)}
    mouse = make_mouse("mouse-1", (2, 5))
    arena = make_arena((mouse,), row, walls=walls)

    # Frontier cells are (1, 5) [1 step away] and (8, 5) [6 steps away, closer to the center].
    assert paths(CoinEvacuationStrategy().decide(arena)) == {"mouse-1": [[1, 5]]}


def test_follower_close_to_the_scout_waits() -> None:
    row = {(x, 1) for x in range(1, 6)}
    walls = {(x, 0) for x in range(7)} | {(x, 2) for x in range(7)} | {(0, 1)}
    mice = (make_mouse("a", (1, 1)), make_mouse("b", (2, 1)))
    arena = make_arena(mice, row, walls=walls)

    assert paths(aged(CoinEvacuationStrategy()).decide(arena)) == {"a": [[2, 1], [3, 1], [4, 1]]}


def test_cells_entered_by_a_move_become_known_walkable_cells() -> None:
    strategy = CoinEvacuationStrategy()
    mouse = make_mouse("mouse-1", (1, 1))
    first = paths(strategy.decide(make_arena((mouse,), {(1, 1)})))
    assert first == {"mouse-1": [[1, 2], [1, 3], [1, 4]]}

    done = MoveResult("mouse-1", "move", 3, 3, True, True, (1, 4), "down", None)
    moved = make_mouse("mouse-1", (1, 4))
    strategy.decide(make_arena((moved,), {(1, 4)}, moves=(done,)))

    assert {(1, 2), (1, 3)} <= strategy.world.cells


def test_distance_fields_are_built_once_per_tick(monkeypatch: pytest.MonkeyPatch) -> None:
    import strategy.greedy as greedy

    calls: list[int] = []
    real = greedy.distance_field

    def counting(*args: Any, **kwargs: Any) -> DistanceField:
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(greedy, "distance_field", counting)
    row = {(x, 1) for x in range(1, 9)}
    walls = {(x, 0) for x in range(10)} | {(x, 2) for x in range(10)}
    mice = tuple(make_mouse(f"m{i}", (3 + i, 1)) for i in range(4))

    CoinEvacuationStrategy().decide(make_arena(mice, row, walls=walls))

    assert len(calls) == 4  # exit, coins, frontier, trail


def test_wounded_mouse_with_cheese_heals_instead_of_walking() -> None:
    mouse = make_mouse("mouse-1", (1, 1), hp=50, cheese=1)
    arena = make_arena((mouse,), {(1, 1), (2, 1)}, coins=((2, 1),))

    result = CoinEvacuationStrategy().decide(arena)

    assert result is not None
    assert result["mice"] == [{"id": "mouse-1", "heal": 1}]


def test_healthy_mouse_keeps_its_cheese() -> None:
    mouse = make_mouse("mouse-1", (1, 1), hp=100, cheese=1)
    arena = make_arena((mouse,), {(1, 1), (2, 1)}, coins=((2, 1),))

    assert paths(CoinEvacuationStrategy().decide(arena)) == {"mouse-1": [[2, 1]]}


def test_wounded_mouse_without_cheese_keeps_walking() -> None:
    mouse = make_mouse("mouse-1", (1, 1), hp=25)
    arena = make_arena((mouse,), {(1, 1), (2, 1)}, coins=((2, 1),))

    assert paths(CoinEvacuationStrategy().decide(arena)) == {"mouse-1": [[2, 1]]}


def test_wounded_mouse_in_a_ball_lane_flees_before_healing() -> None:
    lane = {(5, y) for y in range(10)} | {(6, 4)}
    mouse = make_mouse("mouse-1", (5, 4), hp=25, cheese=1)
    arena = make_arena((mouse,), lane, balls=(Ball((5, 2), "down"),))

    assert paths(CoinEvacuationStrategy().decide(arena)) == {"mouse-1": [[6, 4]]}


def test_follower_walks_the_trail_and_stops_at_the_gap() -> None:
    strategy = aged(CoinEvacuationStrategy())
    strategy.world.round_id = "round-1"  # keep the prefilled trail
    strategy.world.trail.update(ROW)
    mice = (make_mouse("a", (9, 1)), make_mouse("b", (1, 1)))

    result = strategy.decide(make_arena(mice, ROW, walls=ROW_WALLS))

    # distance to the scout is 8; the walk of 3 steps would end 5 away, so it stops at 6
    assert paths(result) == {"b": [[2, 1], [3, 1]]}


def test_follower_explores_on_its_own_when_cut_off_from_the_trail() -> None:
    strategy = aged(CoinEvacuationStrategy())
    mice = (make_mouse("a", (1, 1)), make_mouse("b", (3, 1)))
    arena = make_arena(mice, {(1, 1), (3, 1)})

    for _ in range(3):
        assert set(paths(strategy.decide(arena))) == {"a"}
    result = paths(strategy.decide(arena))

    assert result["b"] == [[3, 2], [3, 3], [3, 4]]


def test_scout_is_the_mouse_with_a_cap_and_is_replaced_when_it_dies() -> None:
    strategy = CoinEvacuationStrategy()
    capped = dataclasses.replace(make_mouse("b", (2, 1)), equipment=Equipment(cap=True))
    pair = (make_mouse("a", (1, 1)), capped)
    cells = {(1, 1), (2, 1)}

    strategy.decide(make_arena(pair, cells))
    assert strategy._scout == "b"

    strategy.decide(make_arena((pair[0],), cells))
    assert strategy._scout == "a"


def test_everyone_explores_right_after_the_sortie_begins() -> None:
    row = {(x, 1) for x in range(1, 6)}
    walls = {(x, 0) for x in range(7)} | {(x, 2) for x in range(7)} | {(0, 1)}
    mice = (make_mouse("a", (1, 1)), make_mouse("b", (2, 1)))
    strategy = CoinEvacuationStrategy()

    result = paths(strategy.decide(make_arena(mice, row, walls=walls)))

    assert set(result) == {"a", "b"}


def test_boxed_in_squad_still_tries_to_leave_at_spawn() -> None:
    mice = (make_mouse("a", (5, 5)),)
    arena = make_arena(mice, cells={(5, 5), (5, 6), (4, 5), (6, 5)}, walls={(5, 4)})

    result = paths(CoinEvacuationStrategy().decide(arena))

    assert result["a"]


def test_blind_step_does_not_walk_through_an_active_hatch() -> None:
    strategy = CoinEvacuationStrategy()
    mouse = make_mouse("mouse-1", (1, 1))
    first = make_arena(
        (mouse,), SEALED_ROW, coins=((6, 1),), walls=SEALED_WALLS, moves=(trap_move((3, 1)),)
    )
    strategy.decide(first)
    later = make_arena((mouse,), SEALED_ROW, coins=((6, 1),), walls=SEALED_WALLS, turn_no=20)

    result = strategy.decide(later)

    assert result is None or all([3, 1] not in cmd["path"] for cmd in result["mice"])

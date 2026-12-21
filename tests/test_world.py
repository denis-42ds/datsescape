from collections.abc import Iterable

from models.arena import Arena, parse_arena
from models.geometry import Point
from models.world import WorldMap


def _arena(
    turn: int,
    *,
    round_id: str = "r1",
    cells: Iterable[Point] = (),
    walls: Iterable[Point] = (),
    mice: Iterable[Point] = (),
    evac: Iterable[Point] = (),
) -> Arena:
    return parse_arena(
        {
            "roundId": round_id,
            "turnNo": turn,
            "nextTurnIn": 1.0,
            "size": [10, 10],
            "cells": [list(c) for c in cells],
            "walls": [list(w) for w in walls],
            "mice": [
                {"id": f"m{i}", "position": list(p), "facing": "up", "hp": 100, "speed": 8}
                for i, p in enumerate(mice)
            ],
            "evacuationCells": [list(e) for e in evac],
        }
    )


def test_map_and_exits_accumulate_across_turns() -> None:
    world = WorldMap()
    world.update(_arena(1, cells=[(1, 1)], walls=[(0, 0)]))
    world.update(_arena(2, cells=[(2, 1)], evac=[(5, 5)]))
    assert world.cells == {(1, 1), (2, 1), (5, 5)}
    assert world.walls == {(0, 0)}
    assert world.exits == {(5, 5)}


def test_a_new_round_wipes_the_memory() -> None:
    world = WorldMap()
    world.update(_arena(1, cells=[(1, 1)], mice=[(1, 1)], evac=[(5, 5)]))
    world.update(_arena(2, round_id="r2", cells=[(7, 7)]))
    assert world.round_id == "r2"
    assert world.cells == {(7, 7)}
    assert world.exits == set()
    assert not world.visits


def test_mouse_cells_are_walkable_even_when_not_reported() -> None:
    world = WorldMap()
    world.update(_arena(1, mice=[(3, 3)]))
    assert world.is_walkable((3, 3))


def test_visits_are_counted_once_per_turn_and_standing_still_counts() -> None:
    world = WorldMap()
    world.update(_arena(1, mice=[(4, 4)]))
    world.update(_arena(1, mice=[(4, 4)]))
    world.update(_arena(2, mice=[(4, 4)]))
    assert world.visits[(4, 4)] == 2


def test_frontier_moves_as_the_map_is_revealed() -> None:
    world = WorldMap()
    world.update(_arena(1, cells=[(1, 1)]))
    assert world.frontier == {(1, 1)}
    world.update(_arena(2, cells=[(1, 1), (0, 1), (2, 1), (1, 0), (1, 2)]))
    assert world.frontier == {(0, 1), (2, 1), (1, 0), (1, 2)}


def test_a_cell_enclosed_by_walls_is_not_a_frontier() -> None:
    world = WorldMap()
    world.update(_arena(1, cells=[(5, 5)], walls=[(4, 5), (6, 5), (5, 4), (5, 6)]))
    assert world.frontier == set()


def test_mark_wall_turns_a_cell_into_a_wall_and_updates_the_frontier() -> None:
    world = WorldMap(round_id="r", size=(5, 5), cells={(1, 1), (2, 1)}, frontier={(1, 1), (2, 1)})

    world.mark_wall((2, 1))

    assert (2, 1) in world.walls
    assert (2, 1) not in world.cells
    assert (2, 1) not in world.frontier
    assert (1, 1) in world.frontier


def test_mark_trap_keeps_the_latest_turn_and_reset_clears_it() -> None:
    world = WorldMap(round_id="r")
    world.mark_trap((2, 1), 5)
    world.mark_trap((2, 1), 12)

    assert world.traps == {(2, 1): 12}

    world.reset("r2")

    assert world.traps == {}


def test_mark_walkable_adds_a_cell_and_keeps_walls_walls() -> None:
    world = WorldMap(round_id="r", size=(5, 5), cells={(1, 1)}, walls={(2, 1)})

    world.mark_walkable((1, 2))
    world.mark_walkable((2, 1))

    assert (1, 2) in world.cells
    assert (2, 1) not in world.cells


def test_trail_collects_mouse_cells_and_drops_trap_cells() -> None:
    world = WorldMap()
    world.update(_arena(1, mice=[(3, 3)]))
    world.mark_trail((3, 4))
    assert world.trail == {(3, 3), (3, 4)}

    world.mark_trap((3, 4), 1)
    world.mark_trail((3, 4))

    assert world.trail == {(3, 3)}


def test_a_new_round_wipes_the_trail() -> None:
    world = WorldMap()
    world.update(_arena(1, mice=[(3, 3)]))
    world.update(_arena(2, round_id="r2"))
    assert world.trail == set()

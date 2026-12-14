from collections import Counter

from models.world import WorldMap
from strategy.pathing import descend, distance_field


def make_world(cells: set[tuple[int, int]], visits: Counter | None = None) -> WorldMap:
    return WorldMap(round_id="r", size=(20, 20), cells=set(cells), visits=visits or Counter())


CORRIDOR = {(x, 0) for x in range(6)}


def test_field_gives_step_distance_to_goal() -> None:
    field = distance_field(make_world(CORRIDOR), [(5, 0)])

    assert field[(5, 0)] == 0
    assert field[(0, 0)] == 5


def test_descend_follows_field_up_to_steps() -> None:
    world = make_world(CORRIDOR)
    field = distance_field(world, [(5, 0)])

    assert descend(world, field, (0, 0), 3) == [(1, 0), (2, 0), (3, 0)]


def test_descend_stops_at_goal() -> None:
    world = make_world(CORRIDOR)
    field = distance_field(world, [(2, 0)])

    assert descend(world, field, (0, 0), 8) == [(1, 0), (2, 0)]


def test_path_goes_around_a_gap() -> None:
    cells = {(0, 0), (2, 0), (0, 1), (1, 1), (2, 1)}  # (1, 0) is not walkable
    world = make_world(cells)
    field = distance_field(world, [(2, 0)])

    assert descend(world, field, (0, 0), 8) == [(0, 1), (1, 1), (2, 1), (2, 0)]


def test_blocked_cells_are_not_entered() -> None:
    world = make_world(CORRIDOR)
    field = distance_field(world, [(5, 0)], blocked={(3, 0)})

    assert (0, 0) not in field
    assert descend(world, field, (0, 0), 8) == []


def test_blocked_goal_is_dropped() -> None:
    field = distance_field(make_world(CORRIDOR), [(5, 0)], blocked={(5, 0)})

    assert field == {}


def test_non_walkable_goal_is_dropped() -> None:
    assert distance_field(make_world(CORRIDOR), [(9, 9)]) == {}


def test_max_dist_limits_the_search() -> None:
    field = distance_field(make_world(CORRIDOR), [(5, 0)], max_dist=2)

    assert set(field) == {(5, 0), (4, 0), (3, 0)}


def test_forbidden_end_trims_the_path_but_allows_passing_through() -> None:
    world = make_world(CORRIDOR)
    field = distance_field(world, [(5, 0)])

    assert descend(world, field, (0, 0), 3, forbidden_end={(3, 0)}) == [(1, 0), (2, 0)]
    assert descend(world, field, (0, 0), 3, forbidden_end={(2, 0)}) == [(1, 0), (2, 0), (3, 0)]


def test_forbidden_end_can_empty_the_path() -> None:
    world = make_world(CORRIDOR)
    field = distance_field(world, [(5, 0)])

    assert descend(world, field, (0, 0), 1, forbidden_end={(1, 0)}) == []


def test_ties_prefer_less_visited_cell() -> None:
    cells = {(0, 0), (1, 0), (0, 1), (1, 1)}
    world = make_world(cells, Counter({(1, 0): 5}))
    field = distance_field(world, [(1, 1)])

    assert descend(world, field, (0, 0), 2) == [(0, 1), (1, 1)]


def test_unreachable_start_gives_empty_path() -> None:
    world = make_world(CORRIDOR | {(10, 10)})
    field = distance_field(world, [(5, 0)])

    assert descend(world, field, (10, 10), 8) == []

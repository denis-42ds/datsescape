import pytest

from models.arena import Ball
from models.geometry import Point
from strategy.balls import advance, ball_sweeps

# Real observations from recordings/baseline3.jsonl: vertical lane x=415, y=771..784.
OBSERVED: dict[int, tuple[Point, str]] = {
    10: ((415, 779), "up"),
    11: ((415, 773), "up"),
    13: ((415, 781), "down"),
    14: ((415, 781), "up"),
    15: ((415, 775), "up"),
    16: ((415, 773), "down"),
    17: ((415, 779), "down"),
    18: ((415, 783), "up"),
    19: ((415, 777), "up"),
    20: ((415, 771), "up"),
    22: ((415, 783), "down"),
    23: ((415, 779), "up"),
    24: ((415, 773), "up"),
    25: ((415, 775), "down"),
    29: ((415, 773), "down"),
    30: ((415, 779), "down"),
    32: ((415, 777), "up"),
    33: ((415, 771), "up"),
    46: ((415, 771), "up"),
}
TURNS = sorted(OBSERVED)
PAIRS = list(zip(TURNS, TURNS[1:], strict=False))


def lane_wall(cell: Point) -> bool:
    """The lane spans y=771..784; cells beyond it are walls."""
    return not 771 <= cell[1] <= 784


def all_walls(cell: Point) -> bool:
    return True


@pytest.mark.parametrize(("first", "second"), PAIRS)
def test_advance_matches_recorded_ball(first: int, second: int) -> None:
    position, facing = OBSERVED[first]

    for _turn in range(second - first):
        position, facing, _entered = advance(position, facing, 6, lane_wall)

    assert (position, facing) == OBSERVED[second]


def test_bounce_reports_cells_on_both_sides_of_the_turn() -> None:
    position, facing, entered = advance((415, 775), "up", 6, lane_wall)

    assert (position, facing) == ((415, 773), "down")
    assert entered == [(415, y) for y in (774, 773, 772, 771, 772, 773)]


def test_sweep_includes_start_cell_and_bounce_cells() -> None:
    [sweep] = ball_sweeps(Ball((415, 775), "up"), lane_wall)

    assert sweep == frozenset((415, y) for y in range(771, 776))


def test_sweeps_cover_several_turns() -> None:
    first, second = ball_sweeps(Ball((415, 775), "up"), lane_wall, turns=2)

    assert first == frozenset((415, y) for y in range(771, 776))
    assert second == frozenset((415, y) for y in range(773, 780))


def test_boxed_in_ball_sweeps_only_its_cell() -> None:
    [sweep] = ball_sweeps(Ball((5, 5), "up"), all_walls)

    assert sweep == frozenset({(5, 5)})


def test_unknown_facing_keeps_the_ball_in_place() -> None:
    [sweep] = ball_sweeps(Ball((5, 5), ""), lane_wall)

    assert sweep == frozenset({(5, 5)})

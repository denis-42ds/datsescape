import pytest

from models.geometry import manhattan, neighbours, step


def test_step_follows_the_verified_axes() -> None:
    assert step((5, 5), "down") == (5, 6)
    assert step((5, 5), "up") == (5, 4)
    assert step((5, 5), "left") == (4, 5)
    assert step((5, 5), "right") == (6, 5)


def test_unknown_facing_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown facing"):
        step((0, 0), "north")


def test_neighbours_are_the_four_side_cells() -> None:
    assert set(neighbours((0, 0))) == {(0, -1), (0, 1), (-1, 0), (1, 0)}


def test_manhattan_distance() -> None:
    assert manhattan((1, 2), (4, -2)) == 7

import pytest

from tools.probe import free_neighbours, plan_step_test, summarize, with_scheme


def test_with_scheme_swaps_only_the_scheme() -> None:
    assert (
        with_scheme("https://games-test.datsteam.dev/", "http") == "http://games-test.datsteam.dev/"
    )
    assert with_scheme("http://host:8080/a?b=1", "https") == "https://host:8080/a?b=1"


def test_summarize_separates_the_first_call() -> None:
    stats = summarize([0.5, 0.1, 0.1, 0.3])
    assert stats["first_ms"] == pytest.approx(500)
    assert stats["median_rest_ms"] == pytest.approx(100)
    assert stats["max_ms"] == pytest.approx(500)


def test_summarize_needs_two_measurements() -> None:
    with pytest.raises(ValueError, match="at least two"):
        summarize([0.1])


def test_free_neighbours_keeps_only_side_adjacent_visible_cells() -> None:
    cells = [[5, 5], [6, 5], [5, 4], [6, 6], [9, 9]]
    assert free_neighbours([5, 5], cells) == [[6, 5], [5, 4]]


def _arena() -> dict[str, object]:
    cells = [[x, y] for x in range(8) for y in range(8)]
    mice = [{"id": f"m{i}", "position": [i, i]} for i in range(1, 6)]
    return {"cells": cells, "mice": mice}


def test_step_test_plan_uses_distinct_mice_and_cells() -> None:
    plan = plan_step_test(_arena())
    assert [case.kind for case in plan] == [
        "vertical",
        "horizontal",
        "with_start",
        "facing_path",
        "diagonal",
    ]
    assert len({case.command["id"] for case in plan}) == 5
    steps = [case.command["path"][-1] for case in plan if case.kind != "diagonal"]
    assert len({tuple(step) for step in steps}) == len(steps)


def test_step_test_plan_shapes_match_the_cases() -> None:
    by_kind = {case.kind: case for case in plan_step_test(_arena())}
    vertical = by_kind["vertical"]
    assert vertical.command["path"][0][0] == vertical.start[0]
    horizontal = by_kind["horizontal"]
    assert horizontal.command["path"][0][1] == horizontal.start[1]
    with_start = by_kind["with_start"]
    assert with_start.command["path"][0] == with_start.start
    facing = by_kind["facing_path"]
    assert facing.command["facing"] == "left"
    assert facing.command["path"][0][0] == facing.start[0] + 1
    x, y = by_kind["diagonal"].start
    assert by_kind["diagonal"].command["path"] == [[x + 1, y + 1]]


def test_step_test_plan_is_empty_without_mice() -> None:
    assert plan_step_test({"cells": [[0, 0]], "mice": []}) == []


def test_step_test_plan_skips_cells_occupied_by_mice() -> None:
    arena = {
        "cells": [[1, 0], [1, 1], [1, 2]],
        "mice": [{"id": "m1", "position": [1, 1]}, {"id": "m2", "position": [1, 2]}],
    }
    first = plan_step_test(arena)[0]
    assert first.command["id"] == "m1"
    assert first.command["path"] == [[1, 0]]

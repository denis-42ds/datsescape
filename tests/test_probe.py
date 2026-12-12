import pytest

from tools.probe import free_neighbours, summarize, with_scheme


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

from datetime import UTC, datetime

import pytest

from tools.rounds import describe, main, round_at


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text)


def test_round_365_matches_the_site() -> None:
    clock = round_at(utc("2026-12-17T12:02:40+00:00"))

    assert clock.number == 365
    assert (clock.elapsed_s, clock.left_s) == (610, 740)


def test_round_344_starts_where_the_api_list_ended() -> None:
    assert round_at(utc("2026-12-17T04:00:00+00:00")).number == 344


def test_grid_start_and_the_second_before_it() -> None:
    assert round_at(utc("2026-12-15T13:00:00+00:00")).number == 240
    assert round_at(utc("2026-12-15T12:59:59+00:00")).number == 239


def test_describe_lists_the_current_and_the_next_round() -> None:
    clock = round_at(utc("2026-12-17T12:02:40+00:00"))

    assert describe(clock, UTC) == [
        "round dats-escape-test-365: 11:52:30 - 12:15:00 (elapsed 610 s, left 740 s)",
        "next round dats-escape-test-366 starts in 740 s at 12:15:00",
    ]


def test_main_prints_for_a_given_moment(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--at", "2026-12-17T12:02:40Z"]) == 0

    assert "dats-escape-test-365" in capsys.readouterr().out


def test_main_rejects_a_naive_timestamp() -> None:
    with pytest.raises(SystemExit):
        main(["--at", "2026-12-17T12:02:40"])

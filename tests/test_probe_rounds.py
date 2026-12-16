from datetime import UTC

from tools.probe import describe_rounds, parse_time

NOW = "2026-12-11T12:32:49.388215429Z"
FINISHED = {
    "name": "r1",
    "status": "finished",
    "startAt": "2026-12-11T12:00:00Z",
    "endAt": "2026-12-11T12:20:00Z",
}
ACTIVE = {
    "name": "ratrace-test-1192",
    "status": "active",
    "startAt": "2026-12-11T12:20:00Z",
    "endAt": "2026-12-11T12:40:00Z",
}


def test_parse_time_accepts_nanoseconds() -> None:
    assert parse_time(NOW).microsecond == 388215


def test_describe_active_round_and_next_start() -> None:
    lines = describe_rounds({"now": NOW, "rounds": [FINISHED, ACTIVE]}, UTC)

    assert lines == [
        "server time 12:32:49",
        "active ratrace-test-1192: 12:20:00 - 12:40:00, 769 s in, 430 s left",
        "next round starts in 430 s at 12:40:00",
    ]


def test_describe_without_active_round_uses_the_nearest_future_start() -> None:
    later = {**ACTIVE, "status": "scheduled", "startAt": "2026-12-11T12:40:00Z"}

    lines = describe_rounds({"now": NOW, "rounds": [FINISHED, later]}, UTC)

    assert lines[-1] == "no active round; next starts in 430 s at 12:40:00"


def test_describe_survives_a_malformed_body() -> None:
    assert describe_rounds([]) == ["unexpected /api/rounds body"]
    assert describe_rounds({"now": "x", "rounds": []})[0].startswith("cannot read /api/rounds")

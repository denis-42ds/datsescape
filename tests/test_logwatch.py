from tools.logwatch import new_lines


def test_new_lines_dedupes_by_time_and_message() -> None:
    seen: set[tuple[str, str]] = set()
    body = [{"time": "t1", "message": "a"}, {"time": "t2", "message": "b"}]
    assert new_lines(body, seen) == [("t1", "a"), ("t2", "b")]
    again = [*body, {"time": "t3", "message": "c"}]
    assert new_lines(again, seen) == [("t3", "c")]


def test_new_lines_ignores_malformed_bodies() -> None:
    assert new_lines({"error": "x"}, set()) == []
    assert new_lines(["junk", 1, {"time": "t", "message": "m"}], set()) == [("t", "m")]

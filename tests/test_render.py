from typing import Any

from tools.render import (
    Frame,
    Replay,
    build_payload,
    idle_share,
    last_round_id,
    load_replay,
    render_html,
    revisit_share,
    split_sorties,
    summary_lines,
    travelled,
    vanished,
)


def _mouse(mouse_id: str, x: int, y: int, hp: int = 100) -> dict[str, Any]:
    return {"id": mouse_id, "position": [x, y], "facing": "up", "hp": hp, "speed": 8}


def _body(
    turn: int, mice: list[dict[str, Any]], round_id: str = "r1", **extra: Any
) -> dict[str, Any]:
    return {
        "roundId": round_id,
        "turnNo": turn,
        "nextTurnIn": 1.0,
        "size": [100, 100],
        "mice": mice,
        **extra,
    }


def _frame(turn: int, *mice: tuple[str, tuple[int, int]]) -> Frame:
    return Frame(turn, tuple((i, p, 100) for i, p in mice), (), (), ())


def test_last_round_id_takes_the_latest_valid_body() -> None:
    assert last_round_id([_body(1, [], "a"), "junk", _body(2, [], "b")]) == "b"
    assert last_round_id(["junk", {"x": 1}]) is None


def test_load_replay_keeps_last_body_per_turn_and_filters_the_round() -> None:
    bodies = [
        _body(1, [_mouse("m", 1, 1)], walls=[[5, 5]]),
        _body(1, [_mouse("m", 2, 1)]),
        _body(2, [_mouse("m", 3, 1)], walls=[[6, 6]]),
        _body(3, [], "other"),
    ]
    replay = load_replay(bodies, "r1")
    assert [f.turn for f in replay.frames] == [1, 2]
    assert replay.frames[0].mice[0][1] == (2, 1)
    assert replay.walls == {(5, 5): 1, (6, 6): 2}
    assert replay.size == (100, 100)


def test_unparsable_arena_is_counted_not_fatal() -> None:
    replay = load_replay([_body(1, [{"id": "x"}]), _body(2, [])], "r1")
    assert replay.skipped == 1
    assert [f.turn for f in replay.frames] == [2]


def test_trap_events_come_from_move_reasons() -> None:
    moves = [
        {
            "mouseId": "m",
            "action": "move",
            "requested": 3,
            "steps": 1,
            "completed": False,
            "alive": True,
            "position": [4, 4],
            "facing": "up",
            "reason": "trap",
        }
    ]
    replay = load_replay([_body(1, [_mouse("m", 4, 4)], moves=moves)], "r1")
    assert replay.frames[0].events == (("trap", (4, 4)),)


def test_sorties_split_on_empty_frames_and_squad_growth() -> None:
    a, b = ("a", (1, 1)), ("b", (2, 2))
    frames = [_frame(1, a, b), _frame(2, a, b), _frame(3), _frame(4, a, b)]
    assert [len(s) for s in split_sorties(frames)] == [2, 1]
    grown = [_frame(1, a), _frame(2, a, b)]
    assert len(split_sorties(grown)) == 2


def test_idle_share_counts_unchanged_cells_over_consecutive_turns() -> None:
    frames = [
        _frame(1, ("m", (1, 1))),
        _frame(2, ("m", (1, 1))),
        _frame(3, ("m", (2, 1))),
        _frame(9, ("m", (2, 1))),
    ]
    assert idle_share(frames) == 0.5


def test_vanished_marks_mice_that_left_on_exit_cells() -> None:
    replay = Replay("r1", (10, 10), evac={(5, 5): 1})
    replay.frames = [_frame(1, ("a", (5, 5)), ("b", (1, 1))), _frame(2)]
    gone = {g.position: g.at_exit for g in vanished(replay)}
    assert gone == {(5, 5): True, (1, 1): False}


def test_payload_sorts_points_by_first_seen_and_html_embeds_it() -> None:
    replay = Replay("r1", (10, 10), walls={(2, 2): 5, (1, 1): 1})
    replay.frames = [_frame(1, ("a", (1, 1)))]
    assert build_payload(replay)["walls"] == [[1, 1, 1], [2, 2, 5]]
    html = render_html(replay)
    assert "__DATA__" not in html
    assert '"round":"r1"' in html


def test_travelled_and_revisit_share() -> None:
    frames = [
        _frame(1, ("m", (0, 0))),
        _frame(2, ("m", (3, 0))),
        _frame(3, ("m", (0, 0))),
        _frame(4, ("m", (0, 0))),
    ]
    assert travelled(frames, "m") == 6
    assert revisit_share(frames) == 0.5


def test_summary_lists_gone_mice_with_distance_walked() -> None:
    replay = Replay("r1", (100, 100))
    replay.frames = [
        _frame(1, ("abcdefgh1", (1, 1))),
        _frame(2, ("abcdefgh1", (1, 4))),
        _frame(3),
    ]
    lines = summary_lines(replay)
    assert any("gone abcdefgh turn 3" in line and "walked 3" in line for line in lines)


def test_vanished_reports_the_nearest_visible_ball() -> None:
    replay = Replay("r1", (10, 10))
    before = Frame(1, (("a", (2, 2), 25),), (), ((2, 8), (9, 9)), ())
    replay.frames = [before, _frame(2)]
    assert vanished(replay)[0].ball_distance == 6
    replay.frames = [_frame(1, ("a", (2, 2))), _frame(2)]
    assert vanished(replay)[0].ball_distance is None

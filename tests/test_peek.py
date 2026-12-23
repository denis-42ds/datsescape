from pathlib import Path
from typing import Any

import pytest

from client.recorder import JsonlRecorder, Record
from tools.peek import (
    alive_report,
    depth_report,
    frontier_report,
    known_map,
    load_arenas,
    load_commands,
    main,
    start_report,
    teeth_report,
    trap_report,
)


def arena_record(round_id: str, turn: int, **fields: Any) -> Record:
    body = {"roundId": round_id, "turnNo": turn, "size": [823, 823], **fields}
    return Record(0.0, "GET", "/api/arena", None, 200, body, 0.1)


def move_record(round_id: str, turn: int, *commands: dict[str, Any]) -> Record:
    body = {"roundId": round_id, "turnNo": turn, "mice": list(commands)}
    return Record(0.0, "POST", "/api/move", body, 200, {"code": 0, "errors": []}, 0.1)


def mouse(mouse_id: str, position: list[int]) -> dict[str, Any]:
    return {"id": mouse_id, "position": position}


def test_load_arenas_takes_the_last_round_and_dedupes_turns() -> None:
    records = [
        arena_record("old", 1),
        arena_record("new", 2, mice=[mouse("a", [1, 1])]),
        arena_record("new", 1),
        arena_record("new", 2, mice=[mouse("b", [2, 2])]),
        Record(0.0, "GET", "/api/arena", None, None, None, 0.1, "timeout"),
    ]

    arenas = load_arenas(records)

    assert [a["turnNo"] for a in arenas] == [1, 2]
    assert arenas[1]["mice"][0]["id"] == "b"
    assert load_arenas(records, "old")[0]["roundId"] == "old"
    assert load_arenas(records, "missing") == []


def test_load_commands_filters_by_round() -> None:
    records = [
        move_record("r", 5, {"id": "a", "path": [[1, 0]]}),
        move_record("other", 5, {"id": "b", "path": [[2, 0]]}),
    ]

    assert load_commands(records, "r") == {5: {"a": {"id": "a", "path": [[1, 0]]}}}


def test_depth_report_lists_central_cells_and_radius_buckets() -> None:
    lines = depth_report({(411, 400), (411, 100)}, (411, 411))

    assert lines[0] == "known cells: 2 center: (411, 411)"
    assert lines[1] == "most central known cell (411, 400) radius 11"
    assert "radius 0-24: 1 cells" in lines
    assert "radius 300-324: 1 cells" in lines


def test_frontier_report_counts_cells_touching_unknown() -> None:
    walls = {(0, 1), (2, 1), (1, 0)}

    assert frontier_report({(1, 1)}, walls) == ["known cells: 1 open frontier cells: 1"]
    assert frontier_report({(1, 1)}, walls | {(1, 2)}) == ["known cells: 1 open frontier cells: 0"]


def test_teeth_report_measures_depth_from_the_ring() -> None:
    cells = {(x, 411) for x in range(800, 812)}

    lines = teeth_report(cells, (411, 411))

    assert lines[0].startswith("ring cells: 6 deepest path from ring: 6 at (800, 411)")
    assert "cells within 10 steps of the ring: 6" in lines


def test_teeth_report_without_a_ring() -> None:
    assert teeth_report({(411, 411)}, (411, 411)) == [
        "ring cells: 0, nothing known beyond the ring"
    ]


def test_alive_report_samples_frames() -> None:
    arenas = [
        {"turnNo": 1, "mice": [mouse("a", [1, 1]), mouse("b", [2, 2])]},
        {"turnNo": 2, "mice": [mouse("a", [1, 1])]},
        {"turnNo": 3, "mice": []},
    ]

    assert alive_report(arenas, step=2) == ["mice alive at turns: [(1, 2), (3, 0)]"]


def test_trap_report_separates_new_cells_from_known_ones() -> None:
    records = [
        move_record("r", 1, {"id": "a", "path": [[1, 0], [2, 0], [3, 0]]}),
        arena_record(
            "r", 2, moves=[{"mouseId": "a", "action": "move", "steps": 3, "position": [3, 0]}]
        ),
        move_record("r", 10, {"id": "b", "path": [[3, 0]]}),
        arena_record(
            "r",
            11,
            moves=[
                {
                    "mouseId": "b",
                    "action": "move",
                    "steps": 1,
                    "reason": "trap",
                    "position": [3, 0],
                }
            ],
        ),
    ]
    arenas = load_arenas(records)

    lines = trap_report(arenas, load_commands(records, "r"))

    assert lines == [
        "path steps recorded: 4",
        "trap events: 1 on a cell entered safely >6 turns earlier: 1",
        "distinct cells entered: 3",
    ]


def test_start_report_shows_positions_results_and_commands() -> None:
    records = [
        arena_record("r", 1, mice=[mouse("abcd1234", [5, 5])]),
        move_record("r", 1, {"id": "abcd1234", "path": [[5, 6]]}),
        arena_record(
            "r",
            2,
            mice=[mouse("abcd1234", [5, 6])],
            moves=[
                {
                    "mouseId": "abcd1234",
                    "action": "move",
                    "steps": 1,
                    "requested": 1,
                }
            ],
        ),
    ]
    arenas = load_arenas(records)

    lines = start_report(arenas, load_commands(records, "r"), 1, 1)

    assert lines == ["t1 mice [('abcd', (5, 5))]", "t1 SENT [('abcd', [[5, 6]])]"]


def test_known_map_includes_mouse_cells() -> None:
    arenas = [{"cells": [[1, 1]], "walls": [[0, 0]], "mice": [mouse("a", [2, 2])]}]

    assert known_map(arenas) == ({(1, 1), (2, 2)}, {(0, 0)})


def test_main_prints_a_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "run.jsonl"
    recorder = JsonlRecorder(path)
    recorder.record(arena_record("r", 1, mice=[mouse("a", [1, 1])]))

    assert main(["alive", str(path)]) == 0

    assert "mice alive at turns: [(1, 1)]" in capsys.readouterr().out


def test_main_reports_a_recording_without_arenas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "empty.jsonl"
    JsonlRecorder(path).record(Record(0.0, "GET", "/api/rounds", None, 200, {}, 0.1))

    assert main(["depth", str(path)]) == 0

    assert "no arena records" in capsys.readouterr().out

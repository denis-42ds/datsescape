"""Render a recorded session as a self-contained HTML replay and print a text summary.

Usage (from the repo root):

    python -m tools.render recordings/baseline.jsonl -o replay.html [--round ROUND_ID]

The recording is the JSONL written when DATS_RECORD_PATH is set. Only GET /api/arena
responses are used; the last round in the file is rendered unless --round is given.
"""

import argparse
import json
import sys
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from client.recorder import Record, read_records
from models.arena import Arena, parse_arena
from models.base import ParseError
from models.geometry import Point, manhattan

TEMPLATE_PATH = Path(__file__).with_name("replay_template.html")
TRAP_REASONS = frozenset({"trap", "teleport"})

MouseSeen = tuple[str, Point, int]  # id, position, hp


@dataclass(frozen=True)
class Frame:
    turn: int
    mice: tuple[MouseSeen, ...]
    enemies: tuple[Point, ...]
    balls: tuple[Point, ...]
    events: tuple[tuple[str, Point], ...]


@dataclass(frozen=True)
class Gone:
    """A mouse that was in one frame and absent from the next (died or evacuated)."""

    mouse_id: str
    turn: int
    position: Point
    hp: int
    at_exit: bool
    ball_distance: int | None = None


@dataclass
class Replay:
    round_id: str
    size: Point
    frames: list[Frame] = field(default_factory=list)
    walls: dict[Point, int] = field(default_factory=dict)
    cells: dict[Point, int] = field(default_factory=dict)
    evac: dict[Point, int] = field(default_factory=dict)
    skipped: int = 0


def arena_bodies(records: Iterable[Record]) -> Iterator[Any]:
    """Raw bodies of successful GET /api/arena calls."""
    for record in records:
        if record.path == "/api/arena" and record.status == 200:
            yield record.response


def last_round_id(bodies: Iterable[Any]) -> str | None:
    found: str | None = None
    for body in bodies:
        if isinstance(body, dict) and isinstance(body.get("roundId"), str):
            found = body["roundId"]
    return found


def _frame(arena: Arena) -> Frame:
    return Frame(
        turn=arena.turn_no,
        mice=tuple((m.id, m.position, m.hp) for m in arena.mice),
        enemies=tuple(e.unit.position for e in arena.enemies),
        balls=tuple(b.position for b in arena.balls),
        events=tuple((mv.reason, mv.position) for mv in arena.moves if mv.reason in TRAP_REASONS),
    )


def _remember(target: dict[Point, int], points: Iterable[Point], turn: int) -> None:
    for point in points:
        target.setdefault(point, turn)


def load_replay(bodies: Iterable[Any], round_id: str) -> Replay:
    """Build frames (last body wins per turn) and the map accumulated over the round."""
    replay = Replay(round_id=round_id, size=(0, 0))
    by_turn: dict[int, Frame] = {}
    for body in bodies:
        if not isinstance(body, dict) or body.get("roundId") != round_id:
            continue
        try:
            arena = parse_arena(body)
        except ParseError:
            replay.skipped += 1
            continue
        replay.size = arena.size
        _remember(replay.walls, arena.walls, arena.turn_no)
        _remember(replay.cells, arena.cells, arena.turn_no)
        _remember(replay.evac, arena.evacuation_cells, arena.turn_no)
        by_turn[arena.turn_no] = _frame(arena)
    replay.frames = [by_turn[turn] for turn in sorted(by_turn)]
    return replay


def split_sorties(frames: Sequence[Frame]) -> list[list[Frame]]:
    """Runs of frames with living mice; a sortie ends on an empty frame or when the squad grows."""
    sorties: list[list[Frame]] = []
    current: list[Frame] = []
    for frame in frames:
        grew = bool(current) and len(frame.mice) > len(current[-1].mice)
        if not frame.mice or grew:
            if current:
                sorties.append(current)
            current = []
        if frame.mice:
            current.append(frame)
    if current:
        sorties.append(current)
    return sorties


def idle_share(frames: Sequence[Frame]) -> float:
    """Share of (mouse, consecutive turn) pairs where the mouse did not change its cell."""
    idle = total = 0
    for before, after in zip(frames, frames[1:], strict=False):
        if after.turn != before.turn + 1:
            continue
        positions = {mouse_id: position for mouse_id, position, _ in before.mice}
        for mouse_id, position, _ in after.mice:
            if mouse_id in positions:
                total += 1
                idle += positions[mouse_id] == position
    return idle / total if total else 0.0


def travelled(frames: Sequence[Frame], mouse_id: str) -> int:
    """Manhattan distance one mouse covered between consecutive frames."""
    total = 0
    previous: Point | None = None
    for frame in frames:
        for seen_id, position, _ in frame.mice:
            if seen_id == mouse_id:
                if previous is not None:
                    total += manhattan(previous, position)
                previous = position
    return total


def revisit_share(frames: Sequence[Frame]) -> float:
    """Share of moves that end on a cell the same mouse has already stood on."""
    seen: dict[str, set[Point]] = {}
    last: dict[str, Point] = {}
    moves = revisits = 0
    for frame in frames:
        for mouse_id, position, _ in frame.mice:
            visited = seen.setdefault(mouse_id, set())
            if mouse_id in last and last[mouse_id] != position:
                moves += 1
                revisits += position in visited
            visited.add(position)
            last[mouse_id] = position
    return revisits / moves if moves else 0.0


def _sortie_at(sorties: Sequence[Sequence[Frame]], turn: int) -> Sequence[Frame]:
    started = [sortie for sortie in sorties if sortie[0].turn <= turn]
    return started[-1] if started else []


def vanished(replay: Replay) -> list[Gone]:
    gone: list[Gone] = []
    for before, after in zip(replay.frames, replay.frames[1:], strict=False):
        alive = {mouse_id for mouse_id, _, _ in after.mice}
        for mouse_id, position, hp in before.mice:
            if mouse_id not in alive:
                gone.append(
                    Gone(
                        mouse_id=mouse_id,
                        turn=after.turn,
                        position=position,
                        hp=hp,
                        at_exit=position in replay.evac,
                        ball_distance=min(
                            (manhattan(position, ball) for ball in before.balls), default=None
                        ),
                    )
                )
    return gone


def closest_to(frames: Sequence[Frame], target: Point) -> int:
    return min(manhattan(position, target) for f in frames for _, position, _ in f.mice)


def summary_lines(replay: Replay) -> list[str]:
    frames = replay.frames
    first, last = frames[0].turn, frames[-1].turn
    center = (replay.size[0] // 2, replay.size[1] // 2)
    lines = [
        f"round {replay.round_id}  map {replay.size[0]}x{replay.size[1]}  turns {first}..{last}",
        f"frames {len(frames)}  missing turns {last - first + 1 - len(frames)}"
        f"  unparsed {replay.skipped}",
        f"exit cells seen: {len(replay.evac)}",
    ]
    sorties = split_sorties(frames)
    lines.append(f"sorties: {len(sorties)}")
    for number, sortie in enumerate(sorties, 1):
        lines.append(
            f"  #{number} turns {sortie[0].turn}-{sortie[-1].turn} squad {len(sortie[0].mice)}"
            f" closest to center {closest_to(sortie, center)} idle {idle_share(sortie):.0%}"
            f" revisits {revisit_share(sortie):.0%}"
        )
    gone = vanished(replay)
    avg_hp = sum(item.hp for item in gone) / len(gone) if gone else 0.0
    lines.append(
        f"mice gone: {len(gone)} (at exit cells: {sum(i.at_exit for i in gone)}),"
        f" average last seen hp {avg_hp:.0f}"
    )
    for item in gone[:20]:
        sortie = _sortie_at(sorties, item.turn)
        ball = "no ball in view"
        if item.ball_distance is not None:
            ball = f"ball {item.ball_distance} away"
        lines.append(
            f"  gone {item.mouse_id[:8]} turn {item.turn} at {item.position}"
            f" last hp {item.hp} walked {travelled(sortie, item.mouse_id)} {ball}"
        )
    lines.append(f"overall idle share {idle_share(frames):.0%}")
    return lines


def _by_first_seen(points: dict[Point, int]) -> list[list[int]]:
    return sorted(([x, y, turn] for (x, y), turn in points.items()), key=lambda p: p[2])


def build_payload(replay: Replay) -> dict[str, Any]:
    ids = sorted({mouse_id for f in replay.frames for mouse_id, _, _ in f.mice})
    index = {mouse_id: number for number, mouse_id in enumerate(ids)}
    return {
        "round": replay.round_id,
        "size": list(replay.size),
        "walls": _by_first_seen(replay.walls),
        "cells": _by_first_seen(replay.cells),
        "evac": _by_first_seen(replay.evac),
        "frames": [
            [
                f.turn,
                [[index[i], p[0], p[1], hp] for i, p, hp in f.mice],
                [list(p) for p in f.enemies],
                [list(p) for p in f.balls],
            ]
            for f in replay.frames
        ],
        "events": [[f.turn, reason, p[0], p[1]] for f in replay.frames for reason, p in f.events],
        "deaths": [[g.turn, g.position[0], g.position[1], g.hp] for g in vanished(replay)],
    }


def render_html(replay: Replay) -> str:
    data = json.dumps(build_payload(replay), separators=(",", ":")).replace("</", "<\\/")
    return TEMPLATE_PATH.read_text(encoding="utf-8").replace("__DATA__", data)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("recording", type=Path)
    parser.add_argument("-o", "--output", type=Path, default=Path("replay.html"))
    parser.add_argument("--round", dest="round_id", help="round id (default: the last one)")
    args = parser.parse_args(argv)

    round_id = args.round_id or last_round_id(arena_bodies(read_records(args.recording)))
    if round_id is None:
        print("no arena records in the file", file=sys.stderr)
        return 1
    replay = load_replay(arena_bodies(read_records(args.recording)), round_id)
    if not replay.frames:
        print(f"no parsable frames for round {round_id}", file=sys.stderr)
        return 1
    print("\n".join(summary_lines(replay)))
    args.output.write_text(render_html(replay), encoding="utf-8")
    print(f"written {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

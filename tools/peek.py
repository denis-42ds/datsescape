"""Quick looks at a recording: spawn moves, map depth, frontier, branches, deaths, traps.

    python -m tools.peek start recordings/x.jsonl --from 1 --to 12
    python -m tools.peek depth recordings/x.jsonl
    python -m tools.peek frontier|teeth|alive|traps recordings/x.jsonl

Everything is computed from the last round in the file unless --round is given.
"""

import argparse
import math
from collections import defaultdict, deque
from collections.abc import Iterable, Sequence
from typing import Any

from client.recorder import Record, read_records
from models.geometry import Point, neighbours

Arenas = list[dict[str, Any]]
Commands = dict[int, dict[str, dict[str, Any]]]  # turn -> mouse id -> command

RING_RADIUS = 395  # cells at least this far from the center count as the outer ring
TRAP_REPEAT_TURNS = 6  # a trap re-arms after this many turns


def load_arenas(records: Iterable[Record], round_id: str | None = None) -> Arenas:
    """Arena bodies of one round ordered by turn; defaults to the round seen last."""
    by_round: dict[str, dict[int, dict[str, Any]]] = {}
    last: str | None = None
    for rec in records:
        body = rec.response
        if rec.path != "/api/arena" or rec.status != 200 or not isinstance(body, dict):
            continue
        if "roundId" not in body or "turnNo" not in body:
            continue
        by_round.setdefault(body["roundId"], {})[body["turnNo"]] = body
        last = body["roundId"]
    chosen = round_id or last
    if chosen not in by_round:
        return []
    turns = by_round[chosen]
    return [turns[turn] for turn in sorted(turns)]


def load_commands(records: Iterable[Record], round_id: str | None) -> Commands:
    """Commands we sent, by turn and mouse id (the last one wins)."""
    commands: Commands = {}
    for rec in records:
        body = rec.request
        if rec.path != "/api/move" or not isinstance(body, dict):
            continue
        if round_id is not None and body.get("roundId") != round_id:
            continue
        turn = body.get("turnNo")
        if not isinstance(turn, int):
            continue
        for cmd in body.get("mice", []):
            commands.setdefault(turn, {})[cmd["id"]] = cmd
    return commands


def known_map(arenas: Arenas) -> tuple[set[Point], set[Point]]:
    """Every walkable cell and wall seen during the round."""
    cells: set[Point] = set()
    walls: set[Point] = set()
    for arena in arenas:
        cells.update((c[0], c[1]) for c in arena.get("cells", []))
        cells.update((m["position"][0], m["position"][1]) for m in arena.get("mice", []))
        walls.update((c[0], c[1]) for c in arena.get("walls", []))
    return cells, walls


def _center(arenas: Arenas) -> Point:
    width, height = arenas[0]["size"]
    return (width // 2, height // 2)


def _radius(cell: Point, center: Point) -> float:
    return math.hypot(cell[0] - center[0], cell[1] - center[1])


def depth_report(cells: set[Point], center: Point, top: int = 8, bucket: int = 25) -> list[str]:
    """Most central known cells and a histogram of known cells by radius."""
    lines = [f"known cells: {len(cells)} center: {center}"]
    for cell in sorted(cells, key=lambda c: _radius(c, center))[:top]:
        lines.append(f"most central known cell {cell} radius {_radius(cell, center):.0f}")
    rings: dict[int, int] = defaultdict(int)
    for cell in cells:
        rings[int(_radius(cell, center) // bucket) * bucket] += 1
    for low in sorted(rings):
        lines.append(f"radius {low}-{low + bucket - 1}: {rings[low]} cells")
    return lines


def frontier_report(cells: set[Point], walls: set[Point]) -> list[str]:
    """Known cells that still touch an unknown cell."""
    known = cells | walls
    open_cells = [c for c in cells if any(n not in known for n in neighbours(c))]
    return [f"known cells: {len(cells)} open frontier cells: {len(open_cells)}"]


def teeth_report(cells: set[Point], center: Point, ring_radius: float = RING_RADIUS) -> list[str]:
    """How deep (in steps) the known map reaches from the outer ring."""
    ring = {c for c in cells if _radius(c, center) >= ring_radius}
    depth: dict[Point, int] = {}
    seen = set(ring)
    queue = deque((cell, 0) for cell in ring)
    while queue:
        cell, steps = queue.popleft()
        for near in neighbours(cell):
            if near in cells and near not in seen:
                seen.add(near)
                depth[near] = steps + 1
                queue.append((near, steps + 1))
    if not depth:
        return [f"ring cells: {len(ring)}, nothing known beyond the ring"]
    deepest, steps = max(depth.items(), key=lambda item: item[1])
    lines = [
        f"ring cells: {len(ring)} deepest path from ring: {steps} at {deepest} "
        f"radius {_radius(deepest, center):.0f}"
    ]
    for limit in (10, 20, 40, 80, 160):
        count = sum(1 for d in depth.values() if d <= limit)
        lines.append(f"cells within {limit} steps of the ring: {count}")
    return lines


def alive_report(arenas: Arenas, step: int = 40) -> list[str]:
    """Number of living mice every `step` frames."""
    sample = [(a["turnNo"], len(a.get("mice", []))) for a in arenas[::step]]
    return [f"mice alive at turns: {sample}"]


def trap_report(arenas: Arenas, commands: Commands) -> list[str]:
    """Trap events and whether they hit cells that somebody had entered safely before."""
    passed: dict[Point, list[int]] = defaultdict(list)
    events: list[tuple[int, Point]] = []
    for arena in arenas:
        turn = arena["turnNo"] - 1  # moves[] describes the previous turn
        for move in arena.get("moves", []):
            cmd = commands.get(turn, {}).get(move["mouseId"])
            if move.get("action") != "move" or not cmd or not cmd.get("path"):
                continue
            for cell in cmd["path"][: move["steps"]]:
                passed[(cell[0], cell[1])].append(turn)
            if move.get("reason") in ("trap", "teleport"):
                events.append((turn, (move["position"][0], move["position"][1])))
    again = sum(
        1 for turn, cell in events if any(t < turn - TRAP_REPEAT_TURNS for t in passed[cell])
    )
    return [
        f"path steps recorded: {sum(len(v) for v in passed.values())}",
        f"trap events: {len(events)} on a cell entered safely "
        f">{TRAP_REPEAT_TURNS} turns earlier: {again}",
        f"distinct cells entered: {len(passed)}",
    ]


def start_report(arenas: Arenas, commands: Commands, first: int, last: int) -> list[str]:
    """Positions, results and our commands for a range of turns."""
    lines: list[str] = []
    for arena in arenas:
        turn = arena["turnNo"]
        if not first <= turn <= last:
            continue
        mice = [(m["id"][:4], tuple(m["position"])) for m in arena.get("mice", [])]
        lines.append(f"t{turn} mice {mice}")
        for move in arena.get("moves", []):
            lines.append(
                f"   result {move['mouseId'][:4]} {move['action']} "
                f"{move['steps']}/{move['requested']} {move.get('reason')}"
            )
        sent = commands.get(turn, {})
        if sent:
            summary = [(i[:4], c.get("path") or c.get("heal")) for i, c in sent.items()]
            lines.append(f"t{turn} SENT {summary}")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("recording", help="JSONL recording")
    common.add_argument("--round", dest="round_id", help="round id (default: the last one)")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start", parents=[common], help=start_report.__doc__)
    start.add_argument("--from", dest="first", type=int, default=1)
    start.add_argument("--to", dest="last", type=int, default=12)
    commands.add_parser("depth", parents=[common], help=depth_report.__doc__)
    commands.add_parser("frontier", parents=[common], help=frontier_report.__doc__)
    teeth = commands.add_parser("teeth", parents=[common], help=teeth_report.__doc__)
    teeth.add_argument("--ring", type=float, default=RING_RADIUS)
    alive = commands.add_parser("alive", parents=[common], help=alive_report.__doc__)
    alive.add_argument("--step", type=int, default=40)
    commands.add_parser("traps", parents=[common], help=trap_report.__doc__)
    return parser


def run(args: argparse.Namespace, records: Sequence[Record]) -> list[str]:
    arenas = load_arenas(records, args.round_id)
    if not arenas:
        return ["no arena records in the file"]
    cells, walls = known_map(arenas)
    center = _center(arenas)
    commands = load_commands(records, arenas[0]["roundId"])
    match args.command:
        case "start":
            return start_report(arenas, commands, args.first, args.last)
        case "depth":
            return depth_report(cells, center)
        case "frontier":
            return frontier_report(cells, walls)
        case "teeth":
            return teeth_report(cells, center, args.ring)
        case "alive":
            return alive_report(arenas, args.step)
        case _:
            return trap_report(arenas, commands)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    print("\n".join(run(args, list(read_records(args.recording)))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

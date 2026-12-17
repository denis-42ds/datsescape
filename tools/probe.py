"""Manual probe of the DatsEscape server (see GAME_RULES.md, "Assumptions to verify").

Run by hand from the repo root, against the TEST server:

    python -m tools.probe auth
    python -m tools.probe poll --count 10
    python -m tools.probe latency [--with-http]
    python -m tools.probe burst
    python -m tools.probe post-empty
    python -m tools.probe post-stale
    python -m tools.probe post-dup
    python -m tools.probe send --body '{"mice": [{"id": "<id>", "facing": "up"}]}'

Every call is appended to DATS_RECORD_PATH when it is set. The first arena request spawns
the squad, so run the commands that need an arena when you are ready for that.
"""

import argparse
import json
import re
import statistics
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, tzinfo
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import requests

from client.config import ConfigError, Settings
from client.dotenv import load_dotenv
from client.recorder import JsonlRecorder, NullRecorder, Record, Recorder

TEST_HOST = "games-test.datsteam.dev"
REQUEST_GAP_S = 0.4  # keeps probe calls under the 3 requests/s limit
TIMEOUT_FACTOR = 4  # probe timeouts are looser than the bot's on purpose
STEP_KINDS: tuple[tuple[str, str | None], ...] = (
    ("vertical", "vertical"),
    ("horizontal", "horizontal"),
    ("with_start", None),
    ("facing_path", "east"),
    ("diagonal", None),
)
_FRACTION = re.compile(r"(\.\d{6})\d+")


@dataclass(frozen=True)
class Result:
    status: int | None
    body: Any
    headers: dict[str, str]
    elapsed_s: float
    error: str | None = None


@dataclass
class Ctx:
    settings: Settings
    recorder: Recorder
    session: requests.Session

    def call(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        base_url: str | None = None,
        with_token: bool = True,
        session: requests.Session | None = None,
    ) -> Result:
        """One raw HTTP call without retries or rate limiting; always recorded."""
        url = (base_url or self.settings.base_url).rstrip("/") + path
        headers = {"Accept": "application/json"}
        if with_token:
            headers[self.settings.auth_header] = self.settings.token
        http = session or self.session
        started = time.monotonic()
        try:
            response = http.request(
                method,
                url,
                json=body,
                headers=headers,
                timeout=self.settings.timeout_s * TIMEOUT_FACTOR,
            )
        except requests.RequestException as exc:
            result = Result(None, None, {}, time.monotonic() - started, repr(exc))
        else:
            try:
                payload: Any = response.json()
            except ValueError:
                payload = response.text
            result = Result(
                response.status_code,
                payload,
                {key.lower(): value for key, value in response.headers.items()},
                time.monotonic() - started,
            )
        self.recorder.record(
            Record(
                ts=time.time(),
                method=method,
                path=path,
                request=body,
                status=result.status,
                response=result.body,
                elapsed_s=result.elapsed_s,
                error=result.error,
            )
        )
        return result


def with_scheme(url: str, scheme: str) -> str:
    """Return `url` with its scheme replaced (https -> http and back)."""
    parts = urlsplit(url)
    return urlunsplit((scheme, parts.netloc, parts.path, parts.query, parts.fragment))


def summarize(durations_s: Sequence[float]) -> dict[str, float]:
    """First call (includes connection setup), median of the rest, and the maximum, in ms."""
    if len(durations_s) < 2:
        raise ValueError("need at least two measurements")
    return {
        "first_ms": durations_s[0] * 1000,
        "median_rest_ms": statistics.median(durations_s[1:]) * 1000,
        "max_ms": max(durations_s) * 1000,
    }


def show(label: str, result: Result) -> None:
    retry_after = result.headers.get("retry-after")
    extra = f" retry-after={retry_after}" if retry_after else ""
    error = f" error={result.error}" if result.error else ""
    print(
        f"{label}: status={result.status} elapsed={result.elapsed_s * 1000:.0f}ms"
        f"{extra}{error} body={str(result.body)[:300]}"
    )


def pause() -> None:
    time.sleep(REQUEST_GAP_S)


def arena_result(ctx: Ctx) -> Result:
    result = ctx.call("GET", "/api/arena")
    if result.status != 200 or not isinstance(result.body, dict):
        show("GET /api/arena", result)
        raise SystemExit("arena request failed; see the line above")
    return result


def cmd_auth(ctx: Ctx, args: argparse.Namespace) -> None:
    """A1 (A2: rerun against the other domain)."""
    show("rounds with token", ctx.call("GET", "/api/rounds"))
    pause()
    show("rounds without token", ctx.call("GET", "/api/rounds", with_token=False))


def cmd_poll(ctx: Ctx, args: argparse.Namespace) -> None:
    """A4: turn number and time to the next turn."""
    for _ in range(args.count):
        result = arena_result(ctx)
        arena = result.body
        print(
            f"turn={arena.get('turnNo')} nextTurnIn={arena.get('nextTurnIn')} "
            f"round={arena.get('roundId')} size={arena.get('size')} "
            f"mice={len(arena.get('mice', []))} elapsed={result.elapsed_s * 1000:.0f}ms"
        )
        time.sleep(args.interval)


def cmd_latency(ctx: Ctx, args: argparse.Namespace) -> None:
    """A3: connection cost of https vs http. The http leg sends the token in clear text."""
    schemes = ["https"] + (["http"] if args.with_http else [])
    for scheme in schemes:
        base = with_scheme(ctx.settings.base_url, scheme)
        session = requests.Session()
        durations: list[float] = []
        failures = 0
        for _ in range(args.count):
            result = ctx.call("GET", "/api/rounds", base_url=base, session=session)
            if result.status == 200:
                durations.append(result.elapsed_s)
            else:
                failures += 1
            pause()
        if len(durations) < 2:
            print(f"{scheme}: not enough successful calls (failures={failures})")
            continue
        stats = summarize(durations)
        print(
            f"{scheme}: failures={failures} " + " ".join(f"{k}={v:.0f}" for k, v in stats.items())
        )


def cmd_burst(ctx: Ctx, args: argparse.Namespace) -> None:
    """A5: what the server answers when the rate limit is exceeded."""
    for index in range(args.count):
        show(f"burst {index + 1}", ctx.call("GET", "/api/rounds"))


def _post_move(ctx: Ctx, label: str, body: dict[str, Any]) -> Result:
    result = ctx.call("POST", "/api/move", body)
    show(label, result)
    return result


def cmd_post_empty(ctx: Ctx, args: argparse.Namespace) -> None:
    """A9: an empty command list."""
    arena = arena_result(ctx).body
    _post_move(
        ctx, "POST empty", {"roundId": arena["roundId"], "turnNo": arena["turnNo"], "mice": []}
    )


def cmd_post_stale(ctx: Ctx, args: argparse.Namespace) -> None:
    """A8: a command built for an old turn."""
    arena = arena_result(ctx).body
    body = {"roundId": arena["roundId"], "turnNo": arena["turnNo"] - 1, "mice": []}
    _post_move(ctx, "POST stale turnNo", body)


def free_neighbours(position: Sequence[int], cells: Sequence[Sequence[int]]) -> list[list[int]]:
    """Visible walkable cells that share a side with `position`."""
    visible = {(cell[0], cell[1]) for cell in cells}
    x, y = position
    around = ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
    return [[nx, ny] for nx, ny in around if (nx, ny) in visible]


def format_mouse(mouse: dict[str, Any], cells: Sequence[Sequence[int]]) -> str:
    free = free_neighbours(mouse["position"], cells)
    return (
        f"mouse {mouse['id']} pos={mouse['position']} facing={mouse.get('facing')} "
        f"hp={mouse.get('hp')} speed={mouse.get('speed')} pocket={mouse.get('pocket')} "
        f"equipment={mouse.get('equipment')} dashCooldown={mouse.get('dashCooldown')} "
        f"immunity={mouse.get('immunityTurns')} free_neighbours={free}"
    )


def print_state(arena: dict[str, Any]) -> None:
    print(
        f"turn={arena['turnNo']} round={arena['roundId']} nextTurnIn={arena['nextTurnIn']} "
        f"enemy={len(arena.get('enemy', []))} "
        f"evacuationCells={len(arena.get('evacuationCells', []))}"
    )
    cells = arena.get("cells", [])
    for mouse in arena.get("mice", []):
        print(format_mouse(mouse, cells))
    for move in arena.get("moves", []):
        print("last turn:", json.dumps(move))


def wait_for_turn_after(ctx: Ctx, turn_no: int) -> dict[str, Any]:
    """Poll until the server has moved past `turn_no`, so moves[] shows our command."""
    for _ in range(4):
        arena = arena_result(ctx).body
        if arena["turnNo"] > turn_no:
            return arena
        time.sleep(float(arena.get("nextTurnIn", 0.2)) + 0.05)
    raise SystemExit("the turn did not advance")


def cmd_mice(ctx: Ctx, args: argparse.Namespace) -> None:
    """Print own mice (ids, positions, free neighbour cells) and the last turn results."""
    print_state(arena_result(ctx).body)


def cmd_logs(ctx: Ctx, args: argparse.Namespace) -> None:
    """Print the last messages of GET /api/logs."""
    result = ctx.call("GET", "/api/logs")
    if not isinstance(result.body, list):
        show("GET /api/logs", result)
        return
    for entry in result.body[-args.count :]:
        print(entry.get("time"), entry.get("message"))


def cmd_post_dup(ctx: Ctx, args: argparse.Namespace) -> None:
    """A7: two different commands for one mouse right after a turn change."""
    arena = fresh_arena(ctx, args.min_next)
    mice = arena.get("mice", [])
    if not mice:
        raise SystemExit("no mice in the arena response")
    mouse_id = mice[0]["id"]
    base = {"roundId": arena["roundId"], "turnNo": arena["turnNo"]}
    _post_move(ctx, "POST first (left)", {**base, "mice": [{"id": mouse_id, "facing": "left"}]})
    _post_move(ctx, "POST second (right)", {**base, "mice": [{"id": mouse_id, "facing": "right"}]})
    print_state(wait_for_turn_after(ctx, base["turnNo"]))


def cmd_send(ctx: Ctx, args: argparse.Namespace) -> None:
    """
    A6, A10, A11, A13: send a body; roundId/turnNo come from a fresh arena; then show the result.
    """
    body = json.loads(args.body)
    arena = arena_result(ctx).body
    body.setdefault("roundId", arena["roundId"])
    if not args.no_turn:
        body.setdefault("turnNo", arena["turnNo"])
    if args.delay > 0:
        time.sleep(args.delay)
    _post_move(ctx, "POST custom", body)
    print_state(wait_for_turn_after(ctx, arena["turnNo"]))


def parse_time(value: str) -> datetime:
    """Parse a UTC timestamp; the server sends nanoseconds, so cut the fraction to 6 digits."""
    return datetime.fromisoformat(_FRACTION.sub(r"\1", value).replace("Z", "+00:00"))


def _clock(moment: datetime, tz: tzinfo | None) -> str:
    return moment.astimezone(tz).strftime("%H:%M:%S")


def describe_rounds(body: Any, tz: tzinfo | None = None) -> list[str]:
    """Summarize GET /api/rounds: the active round and when the next one starts.

    Assumes rounds run back to back (seen on the test server), so the next round starts at
    the active round's `endAt`. Times are shown in `tz` (local time by default).
    """
    if not isinstance(body, dict) or not isinstance(body.get("rounds"), list):
        return ["unexpected /api/rounds body"]
    try:
        now = parse_time(body["now"])
        rounds = [item for item in body["rounds"] if isinstance(item, dict)]
        lines = [f"server time {_clock(now, tz)}"]
        active = [item for item in rounds if item.get("status") == "active"]
        if active:
            current = active[-1]
            start, end = parse_time(current["startAt"]), parse_time(current["endAt"])
            left = int((end - now).total_seconds())
            lines.append(
                f"active {current['name']}: {_clock(start, tz)} - {_clock(end, tz)}, "
                f"{int((now - start).total_seconds())} s in, {left} s left"
            )
            lines.append(f"next round starts in {left} s at {_clock(end, tz)}")
            return lines
        upcoming = sorted(start for item in rounds if (start := parse_time(item["startAt"])) > now)
        if upcoming:
            wait = int((upcoming[0] - now).total_seconds())
            lines.append(f"no active round; next starts in {wait} s at {_clock(upcoming[0], tz)}")
        else:
            lines.append(
                "no active or upcoming round in the response (the list may be stale; "
                "try: python -m tools.rounds)"
            )
        return lines
    except (KeyError, ValueError, TypeError) as exc:
        return [f"cannot read /api/rounds: {exc!r}"]


def cmd_rounds(ctx: Ctx, args: argparse.Namespace) -> None:
    """Show the active round and the next start (--raw: the response body)."""
    result = ctx.call("GET", "/api/rounds")
    if args.raw or result.status != 200:
        show("GET /api/rounds", result)
        return
    print("\n".join(describe_rounds(result.body)))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--allow-prod", action="store_true", help="allow a non-test base URL")
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, func: Callable[[Ctx, argparse.Namespace], None]) -> argparse.ArgumentParser:
        sub = commands.add_parser(name, help=func.__doc__)
        sub.set_defaults(func=func)
        return sub

    add("auth", cmd_auth)
    rounds = add("rounds", cmd_rounds)
    rounds.add_argument("--raw", action="store_true", help="print the raw response body")
    poll = add("poll", cmd_poll)
    poll.add_argument("--count", type=int, default=10)
    poll.add_argument("--interval", type=float, default=0.5)
    latency = add("latency", cmd_latency)
    latency.add_argument("--count", type=int, default=20)
    latency.add_argument("--with-http", action="store_true", help="also time plain http")
    burst = add("burst", cmd_burst)
    burst.add_argument("--count", type=int, default=5)
    add("post-empty", cmd_post_empty)
    add("post-stale", cmd_post_stale)
    dup = add("post-dup", cmd_post_dup)
    dup.add_argument("--min-next", type=float, default=0.9)
    step = add("step-test", cmd_step_test)
    step.add_argument("--min-next", type=float, default=0.9)
    step.add_argument("--logs", type=int, default=6)
    add("mice", cmd_mice)
    logs = add("logs", cmd_logs)
    logs.add_argument("--count", type=int, default=10)
    send = add("send", cmd_send)
    send.add_argument("--body", required=True, help="JSON body for POST /api/move")
    send.add_argument("--no-turn", action="store_true", help="omit turnNo from the body")
    send.add_argument("--delay", type=float, default=0.0, help="seconds to wait before the POST")
    return parser


@dataclass(frozen=True)
class StepCase:
    kind: str
    command: dict[str, Any]
    start: list[int]


def pick_neighbour(
    mouse: dict[str, Any],
    cells: Sequence[Sequence[int]],
    taken: set[tuple[int, int]],
    axis: str | None,
) -> list[int] | None:
    """First free neighbour cell not claimed yet, optionally restricted to an axis."""
    x, y = mouse["position"]
    for nx, ny in free_neighbours(mouse["position"], cells):
        if (nx, ny) in taken:
            continue
        if axis == "vertical" and nx != x:
            continue
        if axis == "horizontal" and ny != y:
            continue
        if axis == "east" and nx != x + 1:
            continue
        return [nx, ny]
    return None


def build_command(kind: str, mouse: dict[str, Any], step: list[int] | None) -> dict[str, Any]:
    x, y = mouse["position"]
    if kind == "diagonal" or step is None:
        path = [[x + 1, y + 1]]
    elif kind == "with_start":
        path = [[x, y], step]
    else:
        path = [step]
    command: dict[str, Any] = {"id": mouse["id"], "path": path}
    if kind == "facing_path":
        command["facing"] = "left"
    return command


def plan_step_test(arena: dict[str, Any]) -> list[StepCase]:
    """One command per case, each for its own mouse, none stepping into the same cell."""
    cells = arena.get("cells", [])
    free_mice = list(arena.get("mice", []))
    taken: set[tuple[int, int]] = {
        (mouse["position"][0], mouse["position"][1]) for mouse in free_mice
    }
    plan: list[StepCase] = []
    for kind, axis in STEP_KINDS:
        for mouse in free_mice:
            step = None if kind == "diagonal" else pick_neighbour(mouse, cells, taken, axis)
            if step is None and kind != "diagonal":
                continue
            plan.append(StepCase(kind, build_command(kind, mouse, step), list(mouse["position"])))
            if step is not None:
                taken.add((step[0], step[1]))
            free_mice.remove(mouse)
            break
    return plan


def fresh_arena(ctx: Ctx, min_next: float) -> dict[str, Any]:
    """Poll until a response arrives right after a turn change (nextTurnIn >= min_next)."""
    for _ in range(8):
        arena = arena_result(ctx).body
        left = float(arena["nextTurnIn"])
        if left >= min_next:
            return arena
        time.sleep(left)
    raise SystemExit("could not catch the start of a turn; try a smaller --min-next")


def print_recent_logs(ctx: Ctx, count: int) -> None:
    result = ctx.call("GET", "/api/logs")
    if not isinstance(result.body, list):
        show("GET /api/logs", result)
        return
    for entry in result.body[-count:]:
        print("log:", entry.get("time"), entry.get("message"))


def cmd_step_test(ctx: Ctx, args: argparse.Namespace) -> None:
    """A6, A11 and unclear point 6: five different commands for five mice in one turn."""
    arena = fresh_arena(ctx, args.min_next)
    plan = plan_step_test(arena)
    if not plan:
        raise SystemExit("no mouse with a free neighbour cell")
    body = {
        "roundId": arena["roundId"],
        "turnNo": arena["turnNo"],
        "mice": [case.command for case in plan],
    }
    _post_move(ctx, "POST step-test", body)
    after = wait_for_turn_after(ctx, arena["turnNo"])
    results = {move["mouseId"]: move for move in after.get("moves", [])}
    for case in plan:
        print(f"[{case.kind}] sent={json.dumps(case.command)} start={case.start}")
        move = results.get(case.command["id"])
        if move is None:
            print("    no entry in moves[]")
            continue
        end = move["position"]
        delta = (end[0] - case.start[0], end[1] - case.start[1])
        print(
            f"    moved={delta} facing={move['facing']} reason={move.get('reason')} "
            f"steps={move['steps']}/{move['requested']} completed={move['completed']}"
        )
    print_recent_logs(ctx, args.logs)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    load_dotenv()
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    if urlsplit(settings.base_url).hostname != TEST_HOST and not args.allow_prod:
        print(
            f"refusing to probe {settings.base_url}; use --allow-prod to override", file=sys.stderr
        )
        return 2
    recorder = JsonlRecorder(settings.record_path) if settings.record_path else NullRecorder()
    ctx = Ctx(settings, recorder, requests.Session())
    args.func(ctx, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())

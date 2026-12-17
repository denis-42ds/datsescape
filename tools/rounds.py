"""Round clock of the test server, computed offline from the fixed round grid.

    python -m tools.rounds [--at 2026-12-17T12:02:40Z]

GET /api/rounds stopped listing new rounds (the list ends at round 344), but rounds keep
running back to back. Every round lasts ROUND_SECONDS and starts on a grid anchored at
GRID_START. This is an observation of the test server, not a documented guarantee, and it
may differ on the final server. No token and no network are needed.
"""

import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo

ROUND_SECONDS = 1350
GRID_START = datetime(2026, 12, 15, 13, 0, tzinfo=UTC)  # start of round GRID_NUMBER
GRID_NUMBER = 240
NAME_PREFIX = "dats-escape-test-"


@dataclass(frozen=True)
class RoundClock:
    number: int
    start: datetime
    end: datetime
    now: datetime

    @property
    def name(self) -> str:
        return f"{NAME_PREFIX}{self.number}"

    @property
    def elapsed_s(self) -> int:
        return int((self.now - self.start).total_seconds())

    @property
    def left_s(self) -> int:
        return int((self.end - self.now).total_seconds())


def round_at(moment: datetime) -> RoundClock:
    """The round running at `moment` (timezone-aware), by the fixed grid."""
    index = (moment - GRID_START) // timedelta(seconds=ROUND_SECONDS)
    start = GRID_START + timedelta(seconds=ROUND_SECONDS * index)
    return RoundClock(
        number=GRID_NUMBER + index,
        start=start,
        end=start + timedelta(seconds=ROUND_SECONDS),
        now=moment,
    )


def _clock(moment: datetime, tz: tzinfo | None) -> str:
    return moment.astimezone(tz).strftime("%H:%M:%S")


def describe(clock: RoundClock, tz: tzinfo | None = None) -> list[str]:
    """Human-readable lines; times are shown in `tz` (local time by default)."""
    return [
        f"round {clock.name}: {_clock(clock.start, tz)} - {_clock(clock.end, tz)} "
        f"(elapsed {clock.elapsed_s} s, left {clock.left_s} s)",
        f"next round {NAME_PREFIX}{clock.number + 1} starts in {clock.left_s} s "
        f"at {_clock(clock.end, tz)}",
    ]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--at", help="ISO timestamp with a zone, e.g. 2026-12-17T12:02:40Z")
    args = parser.parse_args(argv)
    moment = datetime.fromisoformat(args.at) if args.at else datetime.now(UTC)
    if moment.tzinfo is None:
        parser.error("--at needs a timezone (for example a trailing Z)")
    print("\n".join(describe(round_at(moment))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

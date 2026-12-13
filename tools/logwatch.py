"""Poll GET /api/logs and append new messages to a file (run it next to the bot).

    python -m tools.logwatch [--out recordings/game.log] [--every 2.0]

The server keeps only recent messages and has no cursor, so lines are deduplicated by
(time, message). Errors such as "not registered" (no squad in this round yet) are printed
once per change and polling continues.
"""

import argparse
import sys
import time
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from client.config import ConfigError, Settings
from client.dotenv import load_dotenv
from client.http import ApiError, GameClient


def new_lines(body: Any, seen: set[tuple[str, str]]) -> list[tuple[str, str]]:
    """Messages of a /api/logs body that were not seen before, in server order."""
    fresh: list[tuple[str, str]] = []
    if not isinstance(body, list):
        return fresh
    for entry in body:
        if not isinstance(entry, dict):
            continue
        key = (str(entry.get("time", "")), str(entry.get("message", "")))
        if key not in seen:
            seen.add(key)
            fresh.append(key)
    return fresh


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=Path("recordings/game.log"))
    parser.add_argument("--every", type=float, default=2.0, help="seconds between polls")
    args = parser.parse_args(argv)

    load_dotenv()
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    # Stay well below the shared 3 req/s limit; a failed poll is simply repeated later.
    client = GameClient(replace(settings, min_request_interval_s=0.5, max_retries=0))
    args.out.parent.mkdir(parents=True, exist_ok=True)

    seen: set[tuple[str, str]] = set()
    last_error: str | None = None
    try:
        while True:
            try:
                body = client.get("/api/logs")
            except ApiError as exc:
                if str(exc) != last_error:
                    print(f"{time.strftime('%H:%M:%S')} logs unavailable: {exc}")
                    last_error = str(exc)
            else:
                last_error = None
                fresh = new_lines(body, seen)
                if fresh:
                    with args.out.open("a", encoding="utf-8") as handle:
                        for stamp, message in fresh:
                            handle.write(f"{stamp} {message}\n")
            time.sleep(args.every)
    except KeyboardInterrupt:
        print("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())

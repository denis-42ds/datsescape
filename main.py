"""Game loop: fetch state -> decide -> send commands, paced by the tick length."""

import logging
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from client.api import GameApi
from client.config import ConfigError, Settings
from client.dotenv import load_dotenv
from client.http import GameClient
from client.recorder import JsonlRecorder, NullRecorder
from strategy.greedy import CoinEvacuationStrategy

log = logging.getLogger("bot")

S = TypeVar("S")
C = TypeVar("C")


@dataclass
class LoopStats:
    ticks: int = 0
    errors: int = 0
    slow_ticks: int = 0


def run_loop(
    fetch_state: Callable[[], S],
    decide: Callable[[S], C | None],
    send: Callable[[C], None],
    *,
    tick_seconds: float,
    max_ticks: int | None = None,
    fallback: Callable[[], C | None] = lambda: None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> LoopStats:
    """Run ticks until `max_ticks` (or forever). Never dies on a failing tick."""
    stats = LoopStats()
    while max_ticks is None or stats.ticks < max_ticks:
        started = clock()
        commands = _decide_safely(fetch_state, decide, fallback, stats)
        _send_safely(send, commands, stats)
        elapsed = clock() - started
        if elapsed > tick_seconds:
            stats.slow_ticks += 1
            log.warning("tick took %.3fs, budget is %.3fs", elapsed, tick_seconds)
        else:
            sleep(tick_seconds - elapsed)
        stats.ticks += 1
    return stats


def _decide_safely(
    fetch_state: Callable[[], S],
    decide: Callable[[S], C | None],
    fallback: Callable[[], C | None],
    stats: LoopStats,
) -> C | None:
    try:
        return decide(fetch_state())
    except NotImplementedError:
        raise
    except Exception:
        stats.errors += 1
        log.exception("fetch/decide failed, using fallback commands")
        return fallback()


def _send_safely(send: Callable[[C], None], commands: C | None, stats: LoopStats) -> None:
    if commands is None:
        return
    try:
        send(commands)
    except NotImplementedError:
        raise
    except Exception:
        stats.errors += 1
        log.exception("sending commands failed")


def main() -> int:
    load_dotenv()
    logging.basicConfig(
        level=os.environ.get("DATS_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        log.error("configuration error: %s", exc)
        return 2
    if settings.tick_seconds is None:
        log.error("DATS_TICK_SECONDS is required to run the loop (see the game docs)")
        return 2

    recorder = JsonlRecorder(settings.record_path) if settings.record_path else NullRecorder()
    api = GameApi(GameClient(settings, recorder=recorder))
    strategy: CoinEvacuationStrategy = CoinEvacuationStrategy()
    send: Callable[[Any], None] = api.send_commands
    try:
        run_loop(api.fetch_state, strategy.decide, send, tick_seconds=settings.tick_seconds)
    except KeyboardInterrupt:
        log.info("stopped by user")
    except NotImplementedError as exc:
        log.error("not wired yet: %s", exc)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())

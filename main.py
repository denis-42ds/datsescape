"""Game loop: fetch state -> decide -> send commands, locked to the server's turn clock."""

import logging
import os
import sys
import time
from collections.abc import Callable, Hashable
from dataclasses import dataclass
from typing import TypeVar

from client.api import GameApi
from client.config import ConfigError, Settings
from client.dotenv import load_dotenv
from client.http import ApiError, GameClient
from client.pacing import TurnPacer
from client.recorder import JsonlRecorder, NullRecorder
from client.responses import CommandRejectedError
from models.base import ParseError
from strategy.greedy import CoinEvacuationStrategy

log = logging.getLogger("bot")

S = TypeVar("S")
C = TypeVar("C")

RETRY_PAUSE_S = 0.2  # sleep between attempts until the turn clock is known
STATS_EVERY = 100  # ticks between loop stats lines


@dataclass
class LoopStats:
    ticks: int = 0
    errors: int = 0
    slow_ticks: int = 0
    late_skips: int = 0
    rejected: int = 0
    repeated_turns: int = 0


def run_loop(
    fetch_state: Callable[[], S],
    decide: Callable[[S], C | None],
    send: Callable[[C], object],
    *,
    timing: Callable[[S], tuple[Hashable, float]],
    pacer: TurnPacer,
    tick_seconds: float,
    max_ticks: int | None = None,
    fallback: Callable[[], C | None] = lambda: None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    stats: LoopStats | None = None,
) -> LoopStats:
    """Act once per server turn; never dies on a failing tick.

    `timing(state)` returns (turn key, seconds until the next turn). The state is fetched
    right after a turn starts, and a command is sent only if it can still land before the
    turn ends, because a late command is rejected as stale.
    """
    stats = stats if stats is not None else LoopStats()
    last_turn: Hashable | None = None
    while max_ticks is None or stats.ticks < max_ticks:
        started = clock()
        state = _fetch_safely(fetch_state, stats)
        fetched_s = clock() - started
        if state is not None:
            turn, next_turn_in = timing(state)
            pacer.observe(next_turn_in, started, clock())
            if turn == last_turn:
                stats.repeated_turns += 1
            else:
                last_turn = turn
                _act(state, decide, send, fallback, pacer, stats, clock)
                elapsed = clock() - started
                log.debug("turn %s handled in %.0f ms", turn, elapsed * 1000)
                if elapsed > tick_seconds:
                    stats.slow_ticks += 1
                    log.warning(
                        "tick overran the turn: %.3fs (fetch %.3fs), turn is %.3fs",
                        elapsed,
                        fetched_s,
                        tick_seconds,
                    )
        stats.ticks += 1
        if stats.ticks % STATS_EVERY == 0:
            log.info("loop stats: %s", stats)
        sleep(pacer.delay_to_next_turn(RETRY_PAUSE_S))
    return stats


def _fetch_safely(fetch_state: Callable[[], S], stats: LoopStats) -> S | None:
    try:
        return fetch_state()
    except NotImplementedError:
        raise
    except (ApiError, ParseError) as exc:
        stats.errors += 1
        log.warning("fetch failed: %s", exc)
    except Exception:
        stats.errors += 1
        log.exception("fetch failed unexpectedly")
    return None


def _act(
    state: S,
    decide: Callable[[S], C | None],
    send: Callable[[C], object],
    fallback: Callable[[], C | None],
    pacer: TurnPacer,
    stats: LoopStats,
    clock: Callable[[], float],
) -> None:
    decide_started = clock()
    commands = _decide_safely(decide, state, fallback, stats)
    decide_s = clock() - decide_started
    if decide_s > 0.2:
        log.warning("decide took %.3fs", decide_s)
    if commands is None:
        return
    if not pacer.can_send():
        stats.late_skips += 1
        log.warning(
            "skipping send: %.2fs left in the turn, a send takes about %.2fs",
            pacer.time_left() or 0.0,
            pacer.send_latency_s,
        )
        return
    sent_at = clock()
    if _send_safely(send, commands, stats):
        pacer.record_send(clock() - sent_at)


def _decide_safely(
    decide: Callable[[S], C | None],
    state: S,
    fallback: Callable[[], C | None],
    stats: LoopStats,
) -> C | None:
    try:
        return decide(state)
    except NotImplementedError:
        raise
    except Exception:
        stats.errors += 1
        log.exception("decide failed, using fallback commands")
        return fallback()


def _send_safely(send: Callable[[C], object], commands: C, stats: LoopStats) -> bool:
    try:
        send(commands)
    except NotImplementedError:
        raise
    except CommandRejectedError as exc:
        stats.rejected += 1
        log.warning("move rejected: %s", exc)
    except ApiError as exc:
        stats.errors += 1
        log.warning("send failed: %s", exc)
    except Exception:
        stats.errors += 1
        log.exception("send failed unexpectedly")
    else:
        return True
    return False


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

    log.info("recording to %s", settings.record_path or "nowhere (DATS_RECORD_PATH is unset)")
    recorder = JsonlRecorder(settings.record_path) if settings.record_path else NullRecorder()
    api = GameApi(GameClient(settings, recorder=recorder))
    strategy = CoinEvacuationStrategy()
    stats = LoopStats()
    try:
        run_loop(
            api.fetch_state,
            strategy.decide,
            api.send_commands,
            timing=lambda state: ((state.round_id, state.turn_no), state.next_turn_in),
            pacer=TurnPacer(),
            tick_seconds=settings.tick_seconds,
            stats=stats,
        )
    except KeyboardInterrupt:
        log.info("stopped by user")
    except NotImplementedError as exc:
        log.error("not wired yet: %s", exc)
        return 3
    finally:
        log.info("loop stats: %s", stats)
    return 0


if __name__ == "__main__":
    sys.exit(main())

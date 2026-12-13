from collections.abc import Callable
from typing import Any

import pytest

from client.http import TransportError
from client.pacing import TurnPacer
from client.responses import CommandRejectedError
from main import LoopStats, run_loop
from tests.conftest import FakeTime

TURN_S = 1.5


class FakeServer:
    """Turn clock with a phase offset; every call costs `latency` seconds of fake time."""

    def __init__(self, time: FakeTime, *, latency: float = 0.3, phase: float = 0.4) -> None:
        self.time = time
        self.latency = latency
        self.phase = phase
        self.sent: list[tuple[str, int]] = []

    def turn_at(self, now: float) -> int:
        return int((now - self.phase) // TURN_S)

    def fetch(self) -> tuple[int, float]:
        self.time.now += self.latency / 2
        turn = self.turn_at(self.time.now)
        remaining = self.phase + (turn + 1) * TURN_S - self.time.now
        self.time.now += self.latency / 2
        return turn, remaining

    def send(self, commands: str) -> None:
        self.time.now += self.latency
        self.sent.append((commands, self.turn_at(self.time.now)))


def _loop(
    fake_time: FakeTime,
    fetch: Callable[[], Any],
    decide: Callable[[Any], Any],
    send: Callable[[Any], object],
    *,
    max_ticks: int,
    fallback: Callable[[], Any] = lambda: None,
) -> LoopStats:
    return run_loop(
        fetch,
        decide,
        send,
        timing=lambda state: state,
        pacer=TurnPacer(clock=fake_time.clock),
        tick_seconds=TURN_S,
        max_ticks=max_ticks,
        fallback=fallback,
        clock=fake_time.clock,
        sleep=fake_time.sleep,
    )


def test_every_command_lands_in_the_turn_it_was_built_for(fake_time: FakeTime) -> None:
    fake_time.now = 10.0
    server = FakeServer(fake_time)
    stats = _loop(
        fake_time, server.fetch, lambda state: f"cmd-{state[0]}", server.send, max_ticks=12
    )
    assert len(server.sent) >= 10
    assert stats.rejected == 0
    for commands, landed in server.sent:
        assert commands == f"cmd-{landed}"
    turns = [landed for _, landed in server.sent]
    assert turns == sorted(set(turns))


def test_send_that_cannot_land_is_skipped(fake_time: FakeTime) -> None:
    sent: list[str] = []
    stats = _loop(fake_time, lambda: ("t1", 0.3), lambda state: "cmd", sent.append, max_ticks=1)
    assert sent == []
    assert stats.late_skips == 1


def test_a_repeated_turn_is_decided_once(fake_time: FakeTime) -> None:
    states = iter([("t1", 1.0), ("t1", 0.9), ("t2", 1.4)])
    sent: list[str] = []
    stats = _loop(fake_time, lambda: next(states), lambda state: state[0], sent.append, max_ticks=3)
    assert sent == ["t1", "t2"]
    assert stats.repeated_turns == 1


def test_decide_failure_uses_fallback_and_loop_survives(fake_time: FakeTime) -> None:
    def boom(state: Any) -> str:
        raise ValueError("boom")

    sent: list[str] = []
    stats = _loop(
        fake_time, lambda: ("t1", 1.4), boom, sent.append, max_ticks=1, fallback=lambda: "SAFE"
    )
    assert sent == ["SAFE"]
    assert stats.errors == 1


def test_fetch_failure_is_counted_and_survived(fake_time: FakeTime) -> None:
    calls: list[int] = []

    def flaky() -> tuple[str, float]:
        calls.append(1)
        if len(calls) == 1:
            raise TransportError("down")
        return ("t1", 1.4)

    sent: list[str] = []
    stats = _loop(fake_time, flaky, lambda state: state[0], sent.append, max_ticks=2)
    assert sent == ["t1"]
    assert (stats.ticks, stats.errors) == (2, 1)


def test_stale_rejection_is_not_counted_as_an_error(fake_time: FakeTime) -> None:
    def send(commands: str) -> None:
        raise CommandRejectedError(["command is for turn 1, the current turn is 2"])

    stats = _loop(fake_time, lambda: ("t1", 1.4), lambda state: "cmd", send, max_ticks=1)
    assert (stats.rejected, stats.errors) == (1, 0)


def test_send_failure_is_counted_and_survived(fake_time: FakeTime) -> None:
    def send(commands: str) -> None:
        raise TransportError("timeout")

    stats = _loop(fake_time, lambda: ("t1", 1.4), lambda state: "cmd", send, max_ticks=1)
    assert (stats.ticks, stats.errors) == (1, 1)


def test_none_commands_are_not_sent(fake_time: FakeTime) -> None:
    sent: list[str] = []
    _loop(fake_time, lambda: ("t1", 1.4), lambda state: None, sent.append, max_ticks=2)
    assert sent == []


def test_slow_tick_is_counted(fake_time: FakeTime) -> None:
    def slow_fetch() -> tuple[str, float]:
        fake_time.now += 4.0
        return ("t1", 1.4)

    stats = _loop(fake_time, slow_fetch, lambda state: "cmd", lambda commands: None, max_ticks=1)
    assert stats.slow_ticks == 1


def test_not_implemented_is_not_swallowed(fake_time: FakeTime) -> None:
    def fetch() -> tuple[str, float]:
        raise NotImplementedError("not wired")

    with pytest.raises(NotImplementedError):
        _loop(fake_time, fetch, lambda state: None, lambda commands: None, max_ticks=1)

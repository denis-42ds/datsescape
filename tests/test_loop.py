import pytest

from main import run_loop
from tests.conftest import FakeTime


def test_runs_requested_ticks_and_paces_them(fake_time: FakeTime) -> None:
    sent: list[str] = []
    stats = run_loop(
        lambda: "state",
        lambda state: f"cmd-{state}",
        sent.append,
        tick_seconds=3.0,
        max_ticks=3,
        clock=fake_time.clock,
        sleep=fake_time.sleep,
    )
    assert sent == ["cmd-state"] * 3
    assert fake_time.sleeps == [3.0] * 3
    assert (stats.ticks, stats.errors, stats.slow_ticks) == (3, 0, 0)


def test_decide_failure_uses_fallback_and_loop_survives(fake_time: FakeTime) -> None:
    sent: list[str] = []

    def decide(state: str) -> str:
        raise ValueError("boom")

    stats = run_loop(
        lambda: "state",
        decide,
        sent.append,
        tick_seconds=1.0,
        max_ticks=2,
        fallback=lambda: "SAFE",
        clock=fake_time.clock,
        sleep=fake_time.sleep,
    )
    assert sent == ["SAFE", "SAFE"]
    assert stats.errors == 2


def test_fetch_failure_uses_fallback(fake_time: FakeTime) -> None:
    sent: list[str] = []

    def fetch() -> str:
        raise RuntimeError("server down")

    stats = run_loop(
        fetch,
        lambda state: "never",
        sent.append,
        tick_seconds=1.0,
        max_ticks=1,
        fallback=lambda: "SAFE",
        clock=fake_time.clock,
        sleep=fake_time.sleep,
    )
    assert sent == ["SAFE"]
    assert stats.errors == 1


def test_send_failure_is_counted_and_survived(fake_time: FakeTime) -> None:
    def send(commands: str) -> None:
        raise RuntimeError("send failed")

    stats = run_loop(
        lambda: "s",
        lambda state: "c",
        send,
        tick_seconds=1.0,
        max_ticks=2,
        clock=fake_time.clock,
        sleep=fake_time.sleep,
    )
    assert (stats.ticks, stats.errors) == (2, 2)


def test_none_commands_are_not_sent(fake_time: FakeTime) -> None:
    sent: list[str] = []
    run_loop(
        lambda: "s",
        lambda state: None,
        sent.append,
        tick_seconds=1.0,
        max_ticks=2,
        clock=fake_time.clock,
        sleep=fake_time.sleep,
    )
    assert sent == []


def test_slow_tick_is_flagged_and_not_slept(fake_time: FakeTime) -> None:
    def slow_fetch() -> str:
        fake_time.now += 4.0
        return "s"

    stats = run_loop(
        slow_fetch,
        lambda state: None,
        lambda commands: None,
        tick_seconds=3.0,
        max_ticks=1,
        clock=fake_time.clock,
        sleep=fake_time.sleep,
    )
    assert stats.slow_ticks == 1
    assert fake_time.sleeps == []


def test_not_implemented_is_not_swallowed(fake_time: FakeTime) -> None:
    def fetch() -> str:
        raise NotImplementedError("not wired")

    with pytest.raises(NotImplementedError):
        run_loop(
            fetch,
            lambda state: None,
            lambda commands: None,
            tick_seconds=1.0,
            max_ticks=1,
            clock=fake_time.clock,
            sleep=fake_time.sleep,
        )

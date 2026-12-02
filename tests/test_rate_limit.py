import pytest

from client.rate_limit import RateLimiter
from tests.conftest import FakeTime


def test_first_call_does_not_sleep(fake_time: FakeTime) -> None:
    limiter = RateLimiter(1.0, clock=fake_time.clock, sleep=fake_time.sleep)
    limiter.wait()
    assert fake_time.sleeps == []


def test_second_call_waits_for_the_interval(fake_time: FakeTime) -> None:
    limiter = RateLimiter(1.0, clock=fake_time.clock, sleep=fake_time.sleep)
    limiter.wait()
    limiter.wait()
    assert fake_time.sleeps == [1.0]


def test_only_remaining_time_is_slept(fake_time: FakeTime) -> None:
    limiter = RateLimiter(1.0, clock=fake_time.clock, sleep=fake_time.sleep)
    limiter.wait()
    fake_time.now += 0.4
    limiter.wait()
    assert fake_time.sleeps == [pytest.approx(0.6)]


def test_zero_interval_never_sleeps(fake_time: FakeTime) -> None:
    limiter = RateLimiter(0.0, clock=fake_time.clock, sleep=fake_time.sleep)
    limiter.wait()
    limiter.wait()
    assert fake_time.sleeps == []

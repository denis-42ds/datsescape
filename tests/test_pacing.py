import pytest

from client.pacing import TurnPacer
from tests.conftest import FakeTime


def test_unknown_clock_allows_sending_and_uses_the_fallback_delay(fake_time: FakeTime) -> None:
    pacer = TurnPacer(clock=fake_time.clock)
    assert pacer.time_left() is None
    assert pacer.can_send()
    assert pacer.delay_to_next_turn(0.2) == 0.2


def test_observe_puts_the_boundary_at_the_request_midpoint(fake_time: FakeTime) -> None:
    pacer = TurnPacer(clock=fake_time.clock)
    pacer.observe(1.0, sent_at=0.0, received_at=0.4)
    fake_time.now = 0.4
    assert pacer.time_left() == pytest.approx(0.8)


def test_send_needs_room_for_its_latency_and_a_margin(fake_time: FakeTime) -> None:
    pacer = TurnPacer(clock=fake_time.clock, send_latency_s=0.4, safety_s=0.15)
    pacer.observe(1.0, 0.0, 0.0)
    fake_time.now = 0.4
    assert pacer.can_send()
    fake_time.now = 0.5
    assert not pacer.can_send()


def test_next_fetch_lands_just_after_the_boundary(fake_time: FakeTime) -> None:
    pacer = TurnPacer(clock=fake_time.clock, lead_s=0.03)
    pacer.observe(1.0, 0.0, 0.0)
    fake_time.now = 0.4
    assert pacer.delay_to_next_turn(0.2) == pytest.approx(0.63)
    fake_time.now = 2.0
    assert pacer.delay_to_next_turn(0.2) == 0.0


def test_send_latency_is_smoothed_and_capped(fake_time: FakeTime) -> None:
    pacer = TurnPacer(
        clock=fake_time.clock, send_latency_s=0.4, smoothing=0.5, max_send_latency_s=0.6
    )
    pacer.record_send(0.2)
    assert pacer.send_latency_s == pytest.approx(0.3)
    pacer.record_send(10.0)
    assert pacer.send_latency_s == 0.6

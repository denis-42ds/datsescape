"""Estimate the server's turn clock from arena responses and decide when to act."""

import time
from collections.abc import Callable


class TurnPacer:
    """Tracks when the next turn starts (local monotonic time) and how long a send takes."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        lead_s: float = 0.03,
        safety_s: float = 0.15,
        send_latency_s: float = 0.4,
        max_send_latency_s: float = 0.6,
        smoothing: float = 0.3,
    ) -> None:
        self._clock = clock
        self._lead_s = lead_s
        self._safety_s = safety_s
        self._send_latency_s = send_latency_s
        self._max_send_latency_s = max_send_latency_s
        self._smoothing = smoothing
        self._next_turn_at: float | None = None

    @property
    def send_latency_s(self) -> float:
        return self._send_latency_s

    def observe(self, next_turn_in: float, sent_at: float, received_at: float) -> None:
        """Update the turn clock from a state response.

        The server computed `next_turn_in` somewhere inside the request, so the midpoint of
        the request is the best guess for the moment it refers to.
        """
        self._next_turn_at = (sent_at + received_at) / 2 + next_turn_in

    def record_send(self, latency_s: float) -> None:
        """Fold a successful send into the latency estimate (capped so we never stop sending)."""
        updated = self._send_latency_s + self._smoothing * (latency_s - self._send_latency_s)
        self._send_latency_s = min(updated, self._max_send_latency_s)

    def time_left(self) -> float | None:
        """Seconds until the current turn ends, or None before the first observation."""
        if self._next_turn_at is None:
            return None
        return self._next_turn_at - self._clock()

    def can_send(self) -> bool:
        """True if a command sent now should still reach the server within this turn."""
        left = self.time_left()
        return left is None or left > self._send_latency_s + self._safety_s

    def delay_to_next_turn(self, fallback_s: float) -> float:
        """Seconds to sleep so the next fetch lands just after the turn changes."""
        if self._next_turn_at is None:
            return fallback_s
        return max(0.0, self._next_turn_at + self._lead_s - self._clock())

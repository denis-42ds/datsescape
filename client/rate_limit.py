"""Minimum-interval rate limiter."""

import time
from collections.abc import Callable


class RateLimiter:
    """Blocks so that consecutive calls are at least `min_interval_s` apart."""

    def __init__(
        self,
        min_interval_s: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._min_interval_s = min_interval_s
        self._clock = clock
        self._sleep = sleep
        self._next_allowed: float | None = None

    def wait(self) -> None:
        """Sleep if needed, then reserve the next slot."""
        if self._min_interval_s <= 0:
            return
        now = self._clock()
        if self._next_allowed is not None and now < self._next_allowed:
            self._sleep(self._next_allowed - now)
            now = self._clock()
        self._next_allowed = now + self._min_interval_s

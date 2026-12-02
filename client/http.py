"""HTTP client with timeouts, retries with backoff, rate limiting and recording."""

import logging
import random
import time
from collections.abc import Callable
from typing import Any

import requests

from client.config import Settings
from client.rate_limit import RateLimiter
from client.recorder import NullRecorder, Record, Recorder

log = logging.getLogger(__name__)

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


class ApiError(Exception):
    """Base error. `retryable` tells the client whether another attempt makes sense."""

    def __init__(
        self, message: str, *, retryable: bool = False, retry_after: float | None = None
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


class HttpStatusError(ApiError):
    """Server answered with a status >= 400."""

    def __init__(self, status: int, body: Any, *, retry_after: float | None = None) -> None:
        super().__init__(
            f"HTTP {status}: {str(body)[:200]}",
            retryable=status in RETRY_STATUSES,
            retry_after=retry_after,
        )
        self.status = status
        self.body = body


class TransportError(ApiError):
    """Network-level failure (timeout, connection error, ...)."""


class InvalidResponseError(ApiError):
    """Server answered 2xx but the body is not valid JSON."""


class GameClient:
    """Thin JSON-over-HTTP client. Returns parsed JSON, raises ApiError subclasses."""

    def __init__(
        self,
        settings: Settings,
        *,
        session: Any | None = None,
        recorder: Recorder | None = None,
        limiter: RateLimiter | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        rng: Callable[[], float] = random.random,
    ) -> None:
        self._settings = settings
        self._session = session if session is not None else requests.Session()
        self._recorder = recorder if recorder is not None else NullRecorder()
        self._sleep = sleep
        self._clock = clock
        self._rng = rng
        self._limiter = limiter or RateLimiter(
            settings.min_request_interval_s, clock=clock, sleep=sleep
        )
        self._headers = {settings.auth_header: settings.token, "Accept": "application/json"}

    def get(self, path: str) -> Any:
        return self.request("GET", path)

    def post(self, path: str, json_body: Any = None) -> Any:
        return self.request("POST", path, json_body)

    def request(self, method: str, path: str, json_body: Any = None) -> Any:
        """Send a request, retrying transient failures within the retry budget."""
        url = self._settings.base_url.rstrip("/") + "/" + path.lstrip("/")
        started = self._clock()
        attempt = 0
        while True:
            try:
                return self._attempt(method, url, path, json_body)
            except ApiError as exc:
                if not exc.retryable or attempt >= self._settings.max_retries:
                    raise
                delay = self._retry_delay(attempt, exc)
                if self._clock() - started + delay > self._settings.retry_budget_s:
                    log.warning("retry budget exhausted for %s %s: %s", method, path, exc)
                    raise
                log.warning(
                    "retrying %s %s in %.2fs (attempt %d): %s",
                    method,
                    path,
                    delay,
                    attempt + 1,
                    exc,
                )
                self._sleep(delay)
                attempt += 1

    def _attempt(self, method: str, url: str, path: str, json_body: Any) -> Any:
        self._limiter.wait()
        started = self._clock()
        try:
            response = self._session.request(
                method,
                url,
                json=json_body,
                headers=self._headers,
                timeout=self._settings.timeout_s,
            )
        except requests.RequestException as exc:
            self._record(method, path, json_body, None, None, started, repr(exc))
            retryable = isinstance(exc, requests.Timeout | requests.ConnectionError)
            raise TransportError(f"{type(exc).__name__}: {exc}", retryable=retryable) from exc

        body, is_json = _parse_body(response)
        self._record(method, path, json_body, response.status_code, body, started, None)
        log.debug(
            "%s %s -> %s in %.3fs", method, path, response.status_code, self._clock() - started
        )
        if response.status_code >= 400:
            raise HttpStatusError(
                response.status_code,
                body,
                retry_after=_parse_retry_after(response.headers.get("Retry-After")),
            )
        if not is_json:
            raise InvalidResponseError(f"Non-JSON body from {method} {path}: {str(body)[:200]}")
        return body

    def _retry_delay(self, attempt: int, exc: ApiError) -> float:
        if exc.retry_after is not None:
            return exc.retry_after
        base = min(self._settings.backoff_max_s, self._settings.backoff_base_s * 2**attempt)
        return base * (0.5 + 0.5 * self._rng())

    def _record(
        self,
        method: str,
        path: str,
        request: Any,
        status: int | None,
        response: Any,
        started: float,
        error: str | None,
    ) -> None:
        self._recorder.record(
            Record(
                ts=time.time(),
                method=method,
                path=path,
                request=request,
                status=status,
                response=response,
                elapsed_s=self._clock() - started,
                error=error,
            )
        )


def _parse_body(response: Any) -> tuple[Any, bool]:
    """Return (body, is_json). Falls back to raw text when the body is not JSON."""
    try:
        return response.json(), True
    except ValueError:
        return response.text, False


def _parse_retry_after(value: str | None) -> float | None:
    """Parse a numeric Retry-After header; HTTP-date values are ignored."""
    if value is None:
        return None
    try:
        seconds = float(value)
    except ValueError:
        return None
    return seconds if seconds >= 0 else None

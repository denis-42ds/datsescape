"""Shared fakes: deterministic time and a scripted HTTP session."""

import json
from typing import Any

import pytest

from client.config import Settings

_NO_JSON = object()


class FakeTime:
    """Clock whose sleep() advances time instantly and records the delays."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class FakeResponse:
    def __init__(
        self,
        status_code: int = 200,
        payload: Any = _NO_JSON,
        text: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload) if payload is not _NO_JSON else text
        self.headers = headers or {}

    def json(self) -> Any:
        if self._payload is _NO_JSON:
            raise ValueError("no json")
        return self._payload


class FakeSession:
    """Returns scripted outcomes in order; raises the ones that are exceptions."""

    def __init__(self, outcomes: list[FakeResponse | Exception]) -> None:
        self._outcomes = list(outcomes)
        self.calls: list[dict[str, Any]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"method": method, "url": url, **kwargs})
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture
def fake_time() -> FakeTime:
    return FakeTime()


@pytest.fixture
def settings() -> Settings:
    return Settings(
        base_url="https://game.example/",
        token="secret-token",
        min_request_interval_s=0.0,
    )

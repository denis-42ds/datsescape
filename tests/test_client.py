from pathlib import Path

import pytest
import requests

from client.config import Settings
from client.http import (
    GameClient,
    HttpStatusError,
    InvalidResponseError,
    TransportError,
)
from client.recorder import JsonlRecorder, read_records
from tests.conftest import FakeResponse, FakeSession, FakeTime


def make_client(
    settings: Settings,
    fake_time: FakeTime,
    outcomes: list[FakeResponse | Exception],
    **kwargs: object,
) -> tuple[GameClient, FakeSession]:
    session = FakeSession(outcomes)
    client = GameClient(
        settings,
        session=session,
        sleep=fake_time.sleep,
        clock=fake_time.clock,
        rng=lambda: 1.0,
        **kwargs,  # type: ignore[arg-type]
    )
    return client, session


def test_success_sends_auth_header_and_joins_url(settings: Settings, fake_time: FakeTime) -> None:
    client, session = make_client(settings, fake_time, [FakeResponse(200, {"ok": True})])
    assert client.post("/api/x", {"a": 1}) == {"ok": True}
    call = session.calls[0]
    assert call["url"] == "https://game.example/api/x"
    assert call["headers"]["X-Auth-Token"] == "secret-token"
    assert call["json"] == {"a": 1}
    assert call["timeout"] == settings.timeout_s


def test_retries_5xx_with_backoff_then_succeeds(settings: Settings, fake_time: FakeTime) -> None:
    client, session = make_client(
        settings, fake_time, [FakeResponse(503, text="busy"), FakeResponse(200, {"ok": 1})]
    )
    assert client.get("/s") == {"ok": 1}
    assert len(session.calls) == 2
    assert fake_time.sleeps == [settings.backoff_base_s]


def test_retry_after_header_is_honored(settings: Settings, fake_time: FakeTime) -> None:
    roomy = Settings(
        base_url=settings.base_url,
        token=settings.token,
        retry_budget_s=5.0,
        min_request_interval_s=0.0,
    )
    client, _ = make_client(
        roomy,
        fake_time,
        [FakeResponse(429, text="slow", headers={"Retry-After": "1.5"}), FakeResponse(200, {})],
    )
    client.get("/s")
    assert fake_time.sleeps == [1.5]


def test_client_error_is_not_retried(settings: Settings, fake_time: FakeTime) -> None:
    client, session = make_client(settings, fake_time, [FakeResponse(400, {"error": "bad"})])
    with pytest.raises(HttpStatusError) as info:
        client.get("/s")
    assert info.value.status == 400
    assert len(session.calls) == 1
    assert fake_time.sleeps == []


def test_gives_up_after_max_retries(settings: Settings, fake_time: FakeTime) -> None:
    outcomes = [FakeResponse(500, text="x") for _ in range(settings.max_retries + 1)]
    client, session = make_client(settings, fake_time, outcomes)
    with pytest.raises(HttpStatusError):
        client.get("/s")
    assert len(session.calls) == settings.max_retries + 1


@pytest.mark.parametrize("error", [requests.Timeout("t"), requests.ConnectionError("c")])
def test_transport_errors_are_retried(
    settings: Settings, fake_time: FakeTime, error: Exception
) -> None:
    client, session = make_client(settings, fake_time, [error, FakeResponse(200, {"ok": 1})])
    assert client.get("/s") == {"ok": 1}
    assert len(session.calls) == 2


def test_non_retryable_request_error_fails_fast(settings: Settings, fake_time: FakeTime) -> None:
    client, session = make_client(settings, fake_time, [requests.exceptions.InvalidURL("bad")])
    with pytest.raises(TransportError):
        client.get("/s")
    assert len(session.calls) == 1


def test_retry_budget_stops_retrying_early(settings: Settings, fake_time: FakeTime) -> None:
    tight = Settings(
        base_url=settings.base_url, token=settings.token, retry_budget_s=0.1, backoff_base_s=0.5
    )
    client, session = make_client(tight, fake_time, [FakeResponse(500, text="x")] * 4)
    with pytest.raises(HttpStatusError):
        client.get("/s")
    assert len(session.calls) == 1


def test_non_json_success_body_raises_without_retry(
    settings: Settings, fake_time: FakeTime
) -> None:
    client, session = make_client(settings, fake_time, [FakeResponse(200, text="<html>")])
    with pytest.raises(InvalidResponseError):
        client.get("/s")
    assert len(session.calls) == 1


def test_every_attempt_is_recorded_without_the_token(
    settings: Settings, fake_time: FakeTime, tmp_path: Path
) -> None:
    path = tmp_path / "rec.jsonl"
    client, _ = make_client(
        settings,
        fake_time,
        [requests.Timeout("t"), FakeResponse(503, text="busy"), FakeResponse(200, {"ok": 1})],
        recorder=JsonlRecorder(path),
    )
    client.post("/api/x", {"a": 1})
    records = list(read_records(path))
    assert [r.status for r in records] == [None, 503, 200]
    assert records[0].error is not None
    assert records[1].response == "busy"
    assert "secret-token" not in path.read_text(encoding="utf-8")

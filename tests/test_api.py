from unittest.mock import Mock

import pytest

from client.api import GameApi
from client.http import GameClient
from client.responses import (
    CommandRejectedError,
    MoveStatus,
)
from models.arena import Arena


def test_fetch_state_requests_and_parses_arena(monkeypatch: pytest.MonkeyPatch) -> None:
    client = Mock(spec=GameClient)
    body = {"roundId": "round-1", "turnNo": 10}
    expected = Mock(spec=Arena)
    client.get.return_value = body

    def fake_parse_arena(value: object) -> Arena:
        assert value is body
        return expected

    monkeypatch.setattr("client.api.parse_arena", fake_parse_arena)

    api = GameApi(client)

    assert api.fetch_state() is expected
    client.get.assert_called_once_with("/api/arena")


def test_send_commands_posts_payload_and_returns_queued() -> None:
    client = Mock(spec=GameClient)
    commands = {
        "roundId": "round-1",
        "turnNo": 10,
        "mice": [{"id": "mouse-1", "path": [[1, 0]]}],
    }
    client.post.return_value = {"code": 0, "errors": []}

    api = GameApi(client)

    assert api.send_commands(commands) is MoveStatus.QUEUED
    client.post.assert_called_once_with("/api/move", commands)


def test_send_commands_returns_already_submitted() -> None:
    client = Mock(spec=GameClient)
    client.post.return_value = {
        "code": 0,
        "errors": ["command already submitted this turn"],
    }

    api = GameApi(client)

    assert api.send_commands({"mice": [{"id": "mouse-1"}]}) is (MoveStatus.ALREADY_SUBMITTED)


def test_send_commands_raises_on_rejected_command() -> None:
    client = Mock(spec=GameClient)
    client.post.return_value = {
        "code": 0,
        "errors": ["command is for turn 9, the current turn is 10"],
    }

    api = GameApi(client)

    with pytest.raises(CommandRejectedError):
        api.send_commands({"mice": [{"id": "mouse-1"}]})


def test_send_commands_rejects_unexpected_response() -> None:
    client = Mock(spec=GameClient)
    client.post.return_value = {"code": 0}

    api = GameApi(client)

    with pytest.raises(CommandRejectedError):
        api.send_commands({"mice": [{"id": "mouse-1"}]})

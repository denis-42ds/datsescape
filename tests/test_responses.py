from typing import Any

import pytest

from client.http import ApiError
from client.responses import (
    ALREADY_SUBMITTED,
    CommandRejectedError,
    MoveStatus,
    error_messages,
    parse_move_ack,
)


def test_empty_errors_means_queued() -> None:
    assert parse_move_ack({"code": 0, "errors": []}) is MoveStatus.QUEUED


def test_already_submitted_is_reported_separately() -> None:
    body = {"code": 0, "errors": [ALREADY_SUBMITTED]}
    assert parse_move_ack(body) is MoveStatus.ALREADY_SUBMITTED


def test_other_errors_are_rejected_and_not_retryable() -> None:
    with pytest.raises(CommandRejectedError) as info:
        parse_move_ack({"code": 0, "errors": ["unknown mouse id: x"]})
    assert info.value.errors == ("unknown mouse id: x",)
    assert isinstance(info.value, ApiError)
    assert not info.value.retryable


def test_already_submitted_mixed_with_other_errors_is_rejected() -> None:
    with pytest.raises(CommandRejectedError):
        parse_move_ack({"code": 0, "errors": [ALREADY_SUBMITTED, "bad path"]})


@pytest.mark.parametrize(
    "body",
    [[], "ok", None, {"code": 0}, {"error": "token is required", "errCode": 1}],
)
def test_unexpected_bodies_are_rejected(body: Any) -> None:
    with pytest.raises(CommandRejectedError):
        parse_move_ack(body)


def test_error_messages_cover_game_and_gateway_shapes() -> None:
    assert error_messages({"code": 3, "errors": ["a", "b"]}) == ["a", "b"]
    assert error_messages({"error": "token is required", "errCode": 1}) == ["token is required"]
    assert error_messages("plain text") == []
    assert error_messages({}) == []

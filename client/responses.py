"""Interpretation of game-level response bodies (acknowledgements and errors)."""

from collections.abc import Mapping
from enum import Enum
from typing import Any

from client.http import ApiError

# Message the server returns (HTTP 200) for a second command in the same turn.
ALREADY_SUBMITTED = "command already submitted this turn"


class MoveStatus(Enum):
    """Outcome of an accepted POST /api/move."""

    QUEUED = "queued"
    ALREADY_SUBMITTED = "already_submitted"


class CommandRejectedError(ApiError):
    """HTTP 200 whose `errors` say the commands were not queued."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("move not queued: " + "; ".join(errors), retryable=False)
        self.errors = tuple(errors)


def error_messages(body: Any) -> list[str]:
    """Messages from a game error body ({errors}) or a gateway error body ({error})."""
    if isinstance(body, Mapping):
        errors = body.get("errors")
        if isinstance(errors, list):
            return [str(item) for item in errors]
        error = body.get("error")
        if isinstance(error, str):
            return [error]
    return []


def parse_move_ack(body: Any) -> MoveStatus:
    """Read the 200 body of POST /api/move; raise CommandRejectedError unless queued.

    A repeated identical command gets ALREADY_SUBMITTED, which callers treat as success.
    """
    if not isinstance(body, Mapping) or not isinstance(body.get("errors"), list):
        raise CommandRejectedError(error_messages(body) or [f"unexpected body: {str(body)[:200]}"])
    errors = error_messages(body)
    if not errors:
        return MoveStatus.QUEUED
    if all(message.strip().lower() == ALREADY_SUBMITTED for message in errors):
        return MoveStatus.ALREADY_SUBMITTED
    raise CommandRejectedError(errors)

"""Typed entry points for the DatsEscape game API."""

from collections.abc import Mapping
from typing import Any

from client.http import GameClient
from client.responses import MoveStatus, parse_move_ack
from models.arena import Arena, parse_arena


class GameApi:
    """Game API wrapper. HTTP and response handling stay in the client layer."""

    def __init__(self, client: GameClient) -> None:
        self._client = client

    def fetch_state(self) -> Arena:
        """Fetch and parse the current arena state."""
        body = self._client.get("/api/arena")
        return parse_arena(body)

    def send_commands(self, commands: Mapping[str, Any]) -> MoveStatus:
        """Submit commands and interpret the game-level acknowledgement.

        The payload should include roundId and turnNo from the fetched arena state.
        """
        body = self._client.post("/api/move", dict(commands))
        return parse_move_ack(body)

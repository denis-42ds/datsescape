"""Game API wrapper. Endpoints are wired once the DatsEscape docs are published."""

from typing import Any

from client.http import GameClient


class GameApi:
    """Typed entry points for the game endpoints (stubs until the docs are out)."""

    def __init__(self, client: GameClient) -> None:
        self._client = client

    def fetch_state(self) -> Any:
        raise NotImplementedError("TODO: wire the state endpoint after the DatsEscape docs")

    def send_commands(self, commands: Any) -> None:
        raise NotImplementedError("TODO: wire the command endpoint after the DatsEscape docs")

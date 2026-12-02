import pytest

from client.api import GameApi
from client.config import Settings
from client.http import GameClient


def test_stub_endpoints_fail_loudly() -> None:
    api = GameApi(GameClient(Settings(base_url="https://x", token="t")))
    with pytest.raises(NotImplementedError):
        api.fetch_state()
    with pytest.raises(NotImplementedError):
        api.send_commands({})

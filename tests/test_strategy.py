from strategy.base import NoopStrategy


def test_noop_strategy_returns_no_commands() -> None:
    assert NoopStrategy().decide({"any": "state"}) is None

import pytest

from client.config import DEFAULT_AUTH_HEADER, ConfigError, Settings

PLANNED_TURN_S = 1.5
RATE_LIMIT_PER_S = 3


def test_from_env_reads_required_and_defaults() -> None:
    settings = Settings.from_env({"DATS_API_URL": "https://x", "DATS_API_TOKEN": "t"})
    assert settings.base_url == "https://x"
    assert settings.token == "t"
    assert settings.auth_header == DEFAULT_AUTH_HEADER
    assert settings.tick_seconds is None
    assert settings.record_path is None


def test_from_env_reads_overrides() -> None:
    settings = Settings.from_env(
        {
            "DATS_API_URL": "https://x",
            "DATS_API_TOKEN": "t",
            "DATS_AUTH_HEADER": "Authorization",
            "DATS_TIMEOUT_S": "1.5",
            "DATS_MAX_RETRIES": "5",
            "DATS_TICK_SECONDS": "3",
            "DATS_RECORD_PATH": "rec.jsonl",
        }
    )
    assert settings.auth_header == "Authorization"
    assert settings.timeout_s == 1.5
    assert settings.max_retries == 5
    assert settings.tick_seconds == 3.0
    assert settings.record_path == "rec.jsonl"


def test_from_env_reports_all_missing_variables() -> None:
    with pytest.raises(ConfigError, match="DATS_API_URL, DATS_API_TOKEN"):
        Settings.from_env({})


@pytest.mark.parametrize(
    ("name", "value"),
    [("DATS_TIMEOUT_S", "abc"), ("DATS_MAX_RETRIES", "1.5"), ("DATS_TICK_SECONDS", "-1")],
)
def test_from_env_rejects_bad_numbers(name: str, value: str) -> None:
    env = {"DATS_API_URL": "https://x", "DATS_API_TOKEN": "t", name: value}
    with pytest.raises(ConfigError, match=name):
        Settings.from_env(env)


def test_token_is_not_in_repr() -> None:
    assert "secret-token" not in repr(Settings(base_url="u", token="secret-token"))


def test_defaults_fit_the_planned_turn_and_rate_limit() -> None:
    settings = Settings(base_url="u", token="t")
    assert settings.auth_header == "X-Auth-Token"
    assert settings.timeout_s < PLANNED_TURN_S
    assert settings.retry_budget_s < PLANNED_TURN_S
    assert 1 / settings.min_request_interval_s <= RATE_LIMIT_PER_S


def test_from_env_defaults_match_dataclass_defaults() -> None:
    from_env = Settings.from_env({"DATS_API_URL": "u", "DATS_API_TOKEN": "t"})
    assert from_env == Settings(base_url="u", token="t")

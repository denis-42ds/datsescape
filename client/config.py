"""Runtime settings loaded from environment variables."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

# Confirmed by the DatsEscape docs and the OpenAPI spec (apiKey scheme).
# Override with DATS_AUTH_HEADER if the organizers ever change it.
DEFAULT_AUTH_HEADER = "X-Auth-Token"

# Defaults are sized for a 1.5 s turn and a limit of 3 requests/s per token:
# a request and its retries must fit inside one turn, requests are >= 1/3 s apart.
# Tune after probing the test server (see GAME_RULES.md, A3-A5).
DEFAULT_TIMEOUT_S = 0.8
DEFAULT_MAX_RETRIES = 2
DEFAULT_RETRY_BUDGET_S = 0.6
DEFAULT_BACKOFF_BASE_S = 0.1
DEFAULT_BACKOFF_MAX_S = 0.4
DEFAULT_MIN_REQUEST_INTERVAL_S = 0.34


class ConfigError(ValueError):
    """Raised when required settings are missing or malformed."""


@dataclass(frozen=True)
class Settings:
    """All client and loop settings. The token is hidden from repr to keep logs clean."""

    base_url: str
    token: str = field(repr=False)
#    auth_header: str = DEFAULT_AUTH_HEADER
#    timeout_s: float = 2.0
#    max_retries: int = 3
#    retry_budget_s: float = 3.0
#    backoff_base_s: float = 0.2
#    backoff_max_s: float = 2.0
#    min_request_interval_s: float = 0.0
    tick_seconds: float | None = None
    record_path: str | None = None

    auth_header: str = DEFAULT_AUTH_HEADER
    timeout_s: float = DEFAULT_TIMEOUT_S
    max_retries: int = DEFAULT_MAX_RETRIES
    retry_budget_s: float = DEFAULT_RETRY_BUDGET_S
    backoff_base_s: float = DEFAULT_BACKOFF_BASE_S
    backoff_max_s: float = DEFAULT_BACKOFF_MAX_S
    min_request_interval_s: float = DEFAULT_MIN_REQUEST_INTERVAL_S

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        """Build settings from the given mapping (defaults to os.environ)."""
        source = os.environ if env is None else env
        base_url = source.get("DATS_API_URL", "").strip()
        token = source.get("DATS_API_TOKEN", "").strip()
        missing = [
            name
            for name, value in (("DATS_API_URL", base_url), ("DATS_API_TOKEN", token))
            if not value
        ]
        if missing:
            raise ConfigError("Missing required environment variables: " + ", ".join(missing))
        return cls(
            base_url=base_url,
            token=token,
            auth_header=source.get("DATS_AUTH_HEADER", "").strip() or DEFAULT_AUTH_HEADER,
#            timeout_s=_read_float(source, "DATS_TIMEOUT_S", 2.0),
#            max_retries=_read_int(source, "DATS_MAX_RETRIES", 3),
#            retry_budget_s=_read_float(source, "DATS_RETRY_BUDGET_S", 3.0),
#            backoff_base_s=_read_float(source, "DATS_BACKOFF_BASE_S", 0.2),
#            backoff_max_s=_read_float(source, "DATS_BACKOFF_MAX_S", 2.0),
#            min_request_interval_s=_read_float(source, "DATS_MIN_REQUEST_INTERVAL_S", 0.0),
            tick_seconds=_read_optional_float(source, "DATS_TICK_SECONDS"),
            record_path=source.get("DATS_RECORD_PATH", "").strip() or None,
#        )
            timeout_s=_read_float(source, "DATS_TIMEOUT_S", DEFAULT_TIMEOUT_S),
            max_retries=_read_int(source, "DATS_MAX_RETRIES", DEFAULT_MAX_RETRIES),
            retry_budget_s=_read_float(source, "DATS_RETRY_BUDGET_S", DEFAULT_RETRY_BUDGET_S),
            backoff_base_s=_read_float(source, "DATS_BACKOFF_BASE_S", DEFAULT_BACKOFF_BASE_S),
            backoff_max_s=_read_float(source, "DATS_BACKOFF_MAX_S", DEFAULT_BACKOFF_MAX_S),
            min_request_interval_s=_read_float(
                source, "DATS_MIN_REQUEST_INTERVAL_S", DEFAULT_MIN_REQUEST_INTERVAL_S
            ),
        )


def _read_optional_float(env: Mapping[str, str], name: str) -> float | None:
    raw = env.get(name, "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc
    if value < 0:
        raise ConfigError(f"{name} must be non-negative, got {raw!r}")
    return value


def _read_float(env: Mapping[str, str], name: str, default: float) -> float:
    value = _read_optional_float(env, name)
    return default if value is None else value


def _read_int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
    if value < 0:
        raise ConfigError(f"{name} must be non-negative, got {raw!r}")
    return value

"""Minimal .env loader (stdlib only): KEY=VALUE lines, real environment variables win."""

import os
from collections.abc import MutableMapping
from pathlib import Path


def parse_dotenv(text: str) -> dict[str, str]:
    """Parse KEY=VALUE lines; skips blanks, comments and malformed lines."""
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip().removeprefix("export ").lstrip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not key:
            continue
        values[key] = _clean_value(value.strip())
    return values


def _clean_value(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value.split(" #", 1)[0].rstrip()


def load_dotenv(path: str | Path = ".env", env: MutableMapping[str, str] | None = None) -> bool:
    """Load `path` into `env` (defaults to os.environ) without overriding set variables.

    Returns False when the file does not exist.
    """
    target = os.environ if env is None else env
    file = Path(path)
    if not file.is_file():
        return False
    for key, value in parse_dotenv(file.read_text(encoding="utf-8")).items():
        target.setdefault(key, value)
    return True

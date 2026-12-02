"""Defensive parsing helpers for server responses."""

from collections.abc import Mapping
from typing import Any, TypeVar, cast

T = TypeVar("T")


class ParseError(ValueError):
    """Raised when a server response does not have the expected shape."""


def as_mapping(value: Any, where: str = "response") -> Mapping[str, Any]:
    """Ensure `value` is a JSON object."""
    if not isinstance(value, Mapping):
        raise ParseError(f"{where}: expected object, got {type(value).__name__}")
    return value


def get_field(data: Mapping[str, Any], key: str, expected: type[T], where: str = "response") -> T:
    """Return a required field of the expected type, or raise ParseError."""
    if key not in data:
        raise ParseError(f"{where}: missing field {key!r}")
    return _coerce(data[key], key, expected, where)


def get_optional(
    data: Mapping[str, Any],
    key: str,
    expected: type[T],
    default: T | None = None,
    where: str = "response",
) -> T | None:
    """Return an optional field (None or absent gives `default`)."""
    value = data.get(key)
    if value is None:
        return default
    return _coerce(value, key, expected, where)


def _coerce(value: Any, key: str, expected: type[T], where: str) -> T:
    if isinstance(value, bool):
        ok = expected is bool
    elif expected is float:
        ok = isinstance(value, int | float)
    else:
        ok = isinstance(value, expected)
    if not ok:
        raise ParseError(
            f"{where}: field {key!r} expected {expected.__name__}, got {type(value).__name__}"
        )
    return cast(T, float(value) if expected is float else value)

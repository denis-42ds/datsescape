import pytest

from models.base import ParseError, as_mapping, get_field, get_optional


def test_as_mapping_rejects_non_objects() -> None:
    with pytest.raises(ParseError, match="expected object"):
        as_mapping([1, 2])


def test_get_field_returns_typed_value() -> None:
    assert get_field({"tick": 5}, "tick", int) == 5


def test_get_field_missing_key() -> None:
    with pytest.raises(ParseError, match="missing field 'tick'"):
        get_field({}, "tick", int)


def test_get_field_wrong_type() -> None:
    with pytest.raises(ParseError, match="expected int, got str"):
        get_field({"tick": "5"}, "tick", int)


def test_bool_is_not_accepted_as_int() -> None:
    with pytest.raises(ParseError):
        get_field({"tick": True}, "tick", int)


def test_int_is_accepted_as_float_and_converted() -> None:
    value = get_field({"r": 3}, "r", float)
    assert value == 3.0
    assert isinstance(value, float)


def test_get_optional_defaults_for_missing_and_null() -> None:
    assert get_optional({}, "x", int, 7) == 7
    assert get_optional({"x": None}, "x", int, 7) == 7
    assert get_optional({"x": 1}, "x", int, 7) == 1


def test_get_optional_still_checks_type() -> None:
    with pytest.raises(ParseError):
        get_optional({"x": "1"}, "x", int)

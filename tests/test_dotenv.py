from pathlib import Path

from client.dotenv import load_dotenv, parse_dotenv


def test_parse_handles_comments_quotes_and_export() -> None:
    text = (
        "# comment\n\nA=1\nexport B=\"two words\"\nC='x'\n"
        'D=5 # note\nE="a # b"\nbad line\n=novalue\n'
    )
    assert parse_dotenv(text) == {"A": "1", "B": "two words", "C": "x", "D": "5", "E": "a # b"}


def test_load_does_not_override_existing_variables(tmp_path: Path) -> None:
    file = tmp_path / ".env"
    file.write_text("A=file\nB=file\n", encoding="utf-8")
    env = {"A": "real"}
    assert load_dotenv(file, env) is True
    assert env == {"A": "real", "B": "file"}


def test_missing_file_is_ignored(tmp_path: Path) -> None:
    env: dict[str, str] = {}
    assert load_dotenv(tmp_path / "nope.env", env) is False
    assert env == {}

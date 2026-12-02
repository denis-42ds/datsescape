"""Request/response recording to JSONL for later replay."""

import json
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class Record:
    """One HTTP attempt. Never contains auth headers."""

    ts: float
    method: str
    path: str
    request: Any
    status: int | None
    response: Any
    elapsed_s: float
    error: str | None = None


class Recorder(Protocol):
    def record(self, record: Record) -> None: ...


class NullRecorder:
    """Recorder that drops everything."""

    def record(self, record: Record) -> None:
        return None


class JsonlRecorder:
    """Appends one JSON object per line."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, record: Record) -> None:
        line = json.dumps(asdict(record), ensure_ascii=False, default=str)
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def read_records(path: str | Path) -> Iterator[Record]:
    """Yield records from a JSONL file, skipping blank lines."""
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield Record(**json.loads(line))

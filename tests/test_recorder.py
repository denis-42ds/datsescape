from pathlib import Path

from client.recorder import JsonlRecorder, NullRecorder, Record, read_records


def _record(path: str = "/x") -> Record:
    return Record(
        ts=1.0,
        method="POST",
        path=path,
        request={"a": 1},
        status=200,
        response={"ok": "да"},
        elapsed_s=0.1,
    )


def test_jsonl_roundtrip(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "rec.jsonl"
    recorder = JsonlRecorder(target)
    recorder.record(_record("/a"))
    recorder.record(_record("/b"))
    assert [r.path for r in read_records(target)] == ["/a", "/b"]
    assert next(read_records(target)).response == {"ok": "да"}


def test_null_recorder_accepts_records() -> None:
    NullRecorder().record(_record())

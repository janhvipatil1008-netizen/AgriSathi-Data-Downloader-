from __future__ import annotations

import json
from pathlib import Path

from src.manifest import ManifestRecord, ManifestWriter


def _sample_record(**overrides) -> ManifestRecord:
    base = dict(
        run_id="abc12345",
        source="agmarknet",
        tier=1,
        url="https://example.com/api",
        params={"key": "val"},
        http_method="GET",
        http_status=200,
        fetched_at="2026-04-18T10:00:00Z",
        fetch_elapsed_ms=123.4,
        content_type="application/json",
        raw_bytes=512,
        sha256="abc" * 20 + "ab",
        raw_path="data/raw/agmarknet/2026-04-18/abc123.json",
        clean_path=None,
        quarantine_path=None,
        rows_fetched=100,
        rows_clean=98,
        rows_quarantined=2,
    )
    base.update(overrides)
    return ManifestRecord(**base)


def test_append_creates_file(tmp_path: Path):
    writer = ManifestWriter(tmp_path, "agmarknet", "abc12345")
    writer.append(_sample_record())
    assert writer.path.exists()


def test_append_valid_jsonl(tmp_path: Path):
    writer = ManifestWriter(tmp_path, "agmarknet", "abc12345")
    writer.append(_sample_record())
    writer.append(_sample_record(rows_fetched=50, rows_clean=49, rows_quarantined=1))
    lines = writer.path.read_text().strip().splitlines()
    assert len(lines) == 2
    for line in lines:
        record = json.loads(line)
        assert record["source"] == "agmarknet"
        assert record["tier"] == 1


def test_append_is_incremental(tmp_path: Path):
    writer = ManifestWriter(tmp_path, "agmarknet", "run001")
    for i in range(5):
        writer.append(_sample_record(rows_fetched=i))
    lines = writer.path.read_text().strip().splitlines()
    assert len(lines) == 5

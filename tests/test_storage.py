from __future__ import annotations

import hashlib
from pathlib import Path

from src.storage import RawStorage


def test_write_raw_creates_file(tmp_path: Path):
    storage = RawStorage(tmp_path)
    data = b"hello agrisathi"
    result = storage.write_raw("test_source", data, suffix=".json")
    assert result.path.exists()
    assert result.size_bytes == len(data)
    assert result.sha256 == hashlib.sha256(data).hexdigest()


def test_write_raw_is_idempotent(tmp_path: Path):
    storage = RawStorage(tmp_path)
    data = b"same data"
    r1 = storage.write_raw("src", data)
    r2 = storage.write_raw("src", data)
    assert r1.path == r2.path


def test_verify_ok(tmp_path: Path):
    storage = RawStorage(tmp_path)
    result = storage.write_raw("src", b"verify me")
    assert storage.verify(result) is True


def test_verify_fails_on_tamper(tmp_path: Path):
    storage = RawStorage(tmp_path)
    result = storage.write_raw("src", b"original")
    result.path.write_bytes(b"tampered")
    assert storage.verify(result) is False

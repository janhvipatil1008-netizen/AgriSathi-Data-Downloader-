from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class RawStorageResult:
    path: Path
    sha256: str
    size_bytes: int


class RawStorage:
    def __init__(self, raw_root: Path) -> None:
        self._root = raw_root

    def write_raw(self, source: str, raw_bytes: bytes, suffix: str = ".bin") -> RawStorageResult:
        """Write immutable raw bytes. Path: raw_root/{source}/{date}/{sha256[:12]}{suffix}"""
        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        dest_dir = self._root / source / date_str
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"{sha256[:12]}{suffix}"
        if not dest.exists():
            dest.write_bytes(raw_bytes)
        return RawStorageResult(path=dest, sha256=sha256, size_bytes=len(raw_bytes))

    def verify(self, result: RawStorageResult) -> bool:
        """Return True if stored file matches the recorded SHA256."""
        if not result.path.exists():
            return False
        actual = hashlib.sha256(result.path.read_bytes()).hexdigest()
        return actual == result.sha256


def write_parquet(df, dest: Path) -> int:
    """Write DataFrame to Parquet, return byte size."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(dest, index=False, engine="pyarrow")
    return dest.stat().st_size

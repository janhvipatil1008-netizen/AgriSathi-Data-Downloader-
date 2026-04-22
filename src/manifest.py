from __future__ import annotations

import dataclasses
import json
import socket
import sys
from dataclasses import dataclass, field
from pathlib import Path


class ManifestWriteError(RuntimeError):
    pass


@dataclass
class ManifestRecord:
    run_id: str
    source: str
    tier: int
    url: str
    params: dict
    http_method: str
    http_status: int
    fetched_at: str           # ISO8601 UTC
    fetch_elapsed_ms: float
    content_type: str
    raw_bytes: int
    sha256: str
    raw_path: str
    clean_path: str | None
    quarantine_path: str | None
    rows_fetched: int
    rows_clean: int
    rows_quarantined: int
    validation_layers_failed: list[str] = field(default_factory=list)
    quarantine_reasons: list[str] = field(default_factory=list)
    pipeline_version: str = "0.1.0"
    python_version: str = field(default_factory=lambda: sys.version.split()[0])
    hostname: str = field(default_factory=socket.gethostname)


class ManifestWriter:
    def __init__(self, manifests_root: Path, source: str, run_id: str) -> None:
        from datetime import datetime, timezone

        date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        manifests_root.mkdir(parents=True, exist_ok=True)
        self._path = manifests_root / f"{source}_{date_str}_{run_id}.jsonl"

    def append(self, record: ManifestRecord) -> None:
        try:
            line = json.dumps(dataclasses.asdict(record), default=str)
        except Exception as exc:
            raise ManifestWriteError(f"Failed to serialize manifest record: {exc}") from exc
        with self._path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    @property
    def path(self) -> Path:
        return self._path

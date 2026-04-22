from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class RunMetrics:
    source: str
    run_id: str
    started_at: datetime

    finished_at: datetime | None = None

    rows_fetched: int = 0
    rows_clean: int = 0
    rows_quarantined: int = 0
    bytes_written_raw: int = 0
    bytes_written_clean: int = 0

    fetch_count: int = 0
    retry_count: int = 0

    validation_report: dict = field(default_factory=dict)
    error: str | None = None

    @property
    def elapsed_seconds(self) -> float | None:
        if self.finished_at:
            return (self.finished_at - self.started_at).total_seconds()
        return None

    def to_log_dict(self) -> dict:
        return {
            "source": self.source,
            "run_id": self.run_id,
            "rows_fetched": self.rows_fetched,
            "rows_clean": self.rows_clean,
            "rows_quarantined": self.rows_quarantined,
            "bytes_written_raw": self.bytes_written_raw,
            "bytes_written_clean": self.bytes_written_clean,
            "fetch_count": self.fetch_count,
            "retry_count": self.retry_count,
            "elapsed_seconds": self.elapsed_seconds,
            "error": self.error,
        }

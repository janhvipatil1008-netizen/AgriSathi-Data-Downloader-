"""
Base class for Tier 2 (RAG corpus) connectors — row-per-document output.

Differences from BaseConnector:
- run() skips normalize_all() and run_all_layers() — scheme/PoP documents
  don't have district/crop FK fields that need validation or range checks
- _write_clean() writes to clean_root/rag_documents/source={name}/data.parquet
  instead of the Tier 1 clean_root/source/date= partition
- Dedup is a simple drop_duplicates(DEDUP_KEY) before write

Everything else is inherited: _http_get, _enforce_rate_limit, _store_raw,
_write_quarantine, FetchResult, manifest writing.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import ClassVar

import pandas as pd
import structlog

from src.connectors.base import BaseConnector
from src.logging_setup import new_run_id
from src.manifest import ManifestRecord, ManifestWriter
from src.run_metrics import RunMetrics
from src.storage import write_parquet


class TierTwoConnector(BaseConnector):
    TIER: ClassVar[int] = 2

    def _write_clean(self, df: pd.DataFrame) -> Path:
        dest = (
            self.config.clean_root
            / "rag_documents"
            / f"source={self.source_name()}"
            / "data.parquet"
        )
        write_parquet(df, dest)
        self.logger.info("storage.clean_written", path=str(dest), rows=len(df))
        return dest

    def run(self) -> RunMetrics:
        run_id = new_run_id()
        structlog.contextvars.bind_contextvars(run_id=run_id, source=self.source_name())
        metrics = RunMetrics(
            source=self.source_name(),
            run_id=run_id,
            started_at=datetime.now(timezone.utc),
        )
        manifest_writer = ManifestWriter(
            self.config.manifests_root, self.source_name(), run_id
        )
        self.logger.info("run.started", dry_run=self.config.dry_run)

        try:
            fetch_results = self.fetch_raw()
            metrics.fetch_count = len(fetch_results)

            storage_results = []
            raw_dfs = []
            for fr in fetch_results:
                sr = self._store_raw(fr)
                storage_results.append(sr)
                metrics.bytes_written_raw += sr.size_bytes
                raw_df = self.parse(fr)
                raw_dfs.append(raw_df)
                metrics.rows_fetched += len(raw_df)
                self.logger.info("parse.complete", rows_parsed=len(raw_df))

            non_empty = [d for d in raw_dfs if not d.empty]
            all_raw = (
                pd.concat(non_empty, ignore_index=True) if non_empty else pd.DataFrame()
            )

            # Split quarantine rows (parse() sets _quarantine_reason on bad rows)
            quarantine_path: Path | None = None
            if not all_raw.empty and "_quarantine_reason" in all_raw.columns:
                mask = all_raw["_quarantine_reason"].notna()
                quarantine_df = all_raw[mask].copy()
                all_raw = all_raw[~mask].drop(columns=["_quarantine_reason"])
                if not quarantine_df.empty:
                    quarantine_df["_quarantine_reasons"] = quarantine_df["_quarantine_reason"].map(lambda r: [r])
                    quarantine_df["_quarantine_stage"] = "parse"
                    quarantine_df = quarantine_df.drop(columns=["_quarantine_reason"])
                    metrics.rows_quarantined += len(quarantine_df)
                    if not self.config.dry_run:
                        quarantine_path = self._write_quarantine(quarantine_df, run_id)
                    self.logger.warning(
                        "quarantine.written",
                        rows=len(quarantine_df),
                        reasons=quarantine_df["_quarantine_reasons"].explode().value_counts().to_dict(),
                    )

            # Dedup only — no normalize_all, no run_all_layers
            final_clean = (
                all_raw.drop_duplicates(subset=self.DEDUP_KEY)
                if self.DEDUP_KEY and not all_raw.empty
                else all_raw
            )
            metrics.rows_clean = len(final_clean)
            self.logger.info("dedup.complete", rows_clean=metrics.rows_clean)

            clean_path: Path | None = None
            if not self.config.dry_run and not final_clean.empty:
                clean_path = self._write_clean(final_clean)
                metrics.bytes_written_clean += clean_path.stat().st_size

            for fr, sr, raw_df in zip(fetch_results, storage_results, raw_dfs):
                manifest_writer.append(ManifestRecord(
                    run_id=run_id,
                    source=self.source_name(),
                    tier=self.TIER,
                    url=fr.url,
                    params=fr.params,
                    http_method="GET",
                    http_status=fr.http_status,
                    fetched_at=fr.fetched_at.isoformat(),
                    fetch_elapsed_ms=0.0,
                    content_type=fr.content_type,
                    raw_bytes=len(fr.raw_bytes),
                    sha256=sr.sha256,
                    raw_path=str(sr.path),
                    clean_path=str(clean_path) if clean_path else None,
                    quarantine_path=str(quarantine_path) if quarantine_path else None,
                    rows_fetched=len(raw_df),
                    rows_clean=metrics.rows_clean,
                    rows_quarantined=metrics.rows_quarantined,
                    validation_layers_failed=[],
                    quarantine_reasons=[],
                ))

        except Exception as exc:
            metrics.error = f"{type(exc).__name__}: {exc}"
            self.logger.error("run.failed", exc_info=True)
            raise
        finally:
            metrics.finished_at = datetime.now(timezone.utc)
            self.logger.info("run.complete", **metrics.to_log_dict())
            structlog.contextvars.unbind_contextvars("run_id", "source")

        return metrics

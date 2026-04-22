from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import ClassVar

import httpx
import pandas as pd
import structlog
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.config import PipelineConfig, get_config
from src.logging_setup import configure_logging, get_logger, new_run_id
from src.manifest import ManifestRecord, ManifestWriter
from src.run_metrics import RunMetrics
from src.storage import RawStorage, RawStorageResult, write_parquet


@dataclass
class FetchResult:
    url: str
    params: dict
    raw_bytes: bytes
    content_type: str
    fetched_at: datetime
    http_status: int
    response_headers: dict


class BaseConnector(ABC):
    TIER: ClassVar[int] = 1
    DEDUP_KEY: ClassVar[list[str]] = []

    def __init__(self, config: PipelineConfig | None = None) -> None:
        self.config = config or get_config()
        configure_logging(self.config.log_level)
        self.logger: structlog.BoundLogger = get_logger(self.source_name())
        self._raw_storage = RawStorage(self.config.raw_root)
        self._last_request_at: float = 0.0
        self._http = self._build_http_client()

    # ------------------------------------------------------------------
    # Abstract interface — subclasses implement these three methods only
    # ------------------------------------------------------------------

    @abstractmethod
    def source_name(self) -> str:
        """Path-safe identifier: 'agmarknet', 'imd_weather', etc."""

    @abstractmethod
    def fetch_raw(self) -> list[FetchResult]:
        """Issue HTTP request(s) via _http_get/_http_post. Return bytes only."""

    @abstractmethod
    def parse(self, fetch_result: FetchResult) -> pd.DataFrame:
        """Parse raw bytes into a DataFrame with source-schema column names.
        Must add _fetch_url and _fetched_at columns."""

    # ------------------------------------------------------------------
    # Orchestration — called externally
    # ------------------------------------------------------------------

    def run(self) -> RunMetrics:
        run_id = new_run_id()
        structlog.contextvars.bind_contextvars(run_id=run_id, source=self.source_name())
        metrics = RunMetrics(
            source=self.source_name(),
            run_id=run_id,
            started_at=datetime.now(timezone.utc),
        )
        manifest_writer = ManifestWriter(self.config.manifests_root, self.source_name(), run_id)

        self.logger.info("run.started", dry_run=self.config.dry_run)

        try:
            fetch_results = self.fetch_raw()
            metrics.fetch_count = len(fetch_results)

            from src.normalize.pipeline import normalize_all
            from src.validate.pipeline import run_all_layers

            # Phase 1: store raw bytes and parse every page into DataFrames.
            # Normalize + validate runs ONCE on the full concatenated dataset so
            # that layer-7 dedup sees all rows together and clean is written once.
            storage_results: list[RawStorageResult] = []
            raw_dfs: list[pd.DataFrame] = []

            for fr in fetch_results:
                sr = self._store_raw(fr)
                storage_results.append(sr)
                metrics.bytes_written_raw += sr.size_bytes

                raw_df = self.parse(fr)
                raw_dfs.append(raw_df)
                metrics.rows_fetched += len(raw_df)
                self.logger.info("parse.complete", rows_parsed=len(raw_df), page=len(raw_dfs))

            # Phase 2: concat, normalize, validate
            all_raw = (
                pd.concat([d for d in raw_dfs if not d.empty], ignore_index=True)
                if any(not d.empty for d in raw_dfs)
                else pd.DataFrame()
            )

            clean_df, quarantine_df = normalize_all(all_raw, self.source_name(), self.config)
            self.logger.info(
                "normalize.complete",
                rows_clean=len(clean_df),
                rows_quarantined=len(quarantine_df),
            )

            val_result = run_all_layers(
                clean_df,
                source_name=self.source_name(),
                dedup_key=self.DEDUP_KEY,
                config=self.config,
            )
            metrics.validation_report = val_result.report

            final_clean = val_result.clean_df
            non_empty = [q for q in [quarantine_df, val_result.quarantine_df] if not q.empty]
            final_quarantine = (
                pd.concat(non_empty, ignore_index=True) if non_empty else pd.DataFrame()
            )

            metrics.rows_clean = len(final_clean)
            metrics.rows_quarantined = len(final_quarantine)

            # Phase 3: write outputs once
            clean_path: Path | None = None
            quarantine_path: Path | None = None

            if not self.config.dry_run:
                if not final_clean.empty:
                    clean_path = self._write_clean(final_clean)
                    metrics.bytes_written_clean += clean_path.stat().st_size
                if not final_quarantine.empty:
                    quarantine_path = self._write_quarantine(final_quarantine, run_id)

            # Phase 4: one manifest entry per HTTP request (raw provenance)
            layers_failed = [k for k, v in val_result.report.items() if v.get("quarantined", 0) > 0]
            all_reasons: list[str] = []
            if not final_quarantine.empty and "_quarantine_reasons" in final_quarantine.columns:
                for cell in final_quarantine["_quarantine_reasons"]:
                    if isinstance(cell, list):
                        all_reasons.extend(cell)
                    elif cell:
                        all_reasons.append(str(cell))
            deduped_reasons = list(dict.fromkeys(all_reasons))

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
                    validation_layers_failed=layers_failed,
                    quarantine_reasons=deduped_reasons,
                ))

        except Exception as exc:
            metrics.error = f"{type(exc).__name__}: {exc}"
            self.logger.error("run.failed", exc_info=True, stage_at_failure="unknown")
            raise
        finally:
            metrics.finished_at = datetime.now(timezone.utc)
            self.logger.info("run.complete", **metrics.to_log_dict())
            structlog.contextvars.unbind_contextvars("run_id", "source")

        return metrics

    # ------------------------------------------------------------------
    # HTTP helpers
    # ------------------------------------------------------------------

    def _http_get(self, url: str, params: dict | None = None, **kwargs) -> httpx.Response:
        return self._request("GET", url, params=params, **kwargs)

    def _http_post(self, url: str, data: dict | None = None, **kwargs) -> httpx.Response:
        return self._request("POST", url, data=data, **kwargs)

    def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        self._enforce_rate_limit()
        attempt_state: dict = {"count": 0}

        @retry(
            stop=stop_after_attempt(self.config.http_retries),
            wait=wait_exponential(multiplier=1, min=2, max=30),
            retry=retry_if_exception_type((httpx.TimeoutException, httpx.HTTPStatusError)),
            before_sleep=lambda rs: self._log_retry(rs, url),
        )
        def _do() -> httpx.Response:
            attempt_state["count"] += 1
            self.logger.debug("http.request", url=url, attempt=attempt_state["count"])
            resp = self._http.request(method, url, **kwargs)
            resp.raise_for_status()
            self.logger.debug(
                "http.response",
                url=url,
                status_code=resp.status_code,
                bytes_received=len(resp.content),
            )
            return resp

        return _do()

    def _enforce_rate_limit(self) -> None:
        min_interval = 1.0 / self.config.rate_limit_rps
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < min_interval:
            time.sleep(min_interval - elapsed)
        self._last_request_at = time.monotonic()

    def _log_retry(self, retry_state: RetryCallState, url: str) -> None:
        self.logger.warning(
            "http.retry",
            url=url,
            attempt=retry_state.attempt_number,
            wait_seconds=getattr(retry_state.next_action, "sleep", None),
        )

    def _build_http_client(self) -> httpx.Client:
        return httpx.Client(
            timeout=self.config.http_timeout_seconds,
            follow_redirects=True,
            headers={"User-Agent": self.config.user_agent},
        )

    # ------------------------------------------------------------------
    # Storage helpers
    # ------------------------------------------------------------------

    def _store_raw(self, fr: FetchResult) -> RawStorageResult:
        suffix = self._content_type_to_suffix(fr.content_type)
        result = self._raw_storage.write_raw(self.source_name(), fr.raw_bytes, suffix=suffix)
        self.logger.info(
            "storage.raw_written",
            path=str(result.path),
            sha256=result.sha256[:12],
            size_bytes=result.size_bytes,
        )
        return result

    def _write_clean(self, df: pd.DataFrame) -> Path:
        from datetime import datetime, timezone

        date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        dest = self.config.clean_root / self.source_name() / f"date={date_str}" / "data.parquet"
        size = write_parquet(df, dest)
        self.logger.info("storage.clean_written", path=str(dest), rows=len(df), size_bytes=size)
        return dest

    def _write_quarantine(self, df: pd.DataFrame, run_id: str) -> Path:
        dest = self.config.quarantine_root / self.source_name() / f"run_{run_id}.parquet"
        write_parquet(df, dest)
        self.logger.warning("storage.quarantine_written", path=str(dest), rows=len(df))
        return dest

    @staticmethod
    def _content_type_to_suffix(content_type: str) -> str:
        ct = content_type.lower().split(";")[0].strip()
        mapping = {
            "application/json": ".json",
            "text/json": ".json",
            "text/csv": ".csv",
            "text/html": ".html",
            "application/pdf": ".pdf",
            "application/octet-stream": ".bin",
        }
        return mapping.get(ct, ".bin")

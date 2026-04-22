"""
Cross-source price reconciler — agmarknet (live) vs data_gov_history (bulk).

Both connectors write mandi price rows. For dates where both sources have
data (agmarknet covers today; data_gov_history covers 2010 to ~2 weeks ago),
there is an overlap window of roughly 12 days.

Winner policy (three-way):
  1. bulk wins   — bulk price_modal > 0 AND NOT NULL (authoritative historical record)
  2. live wins   — bulk invalid (NULL or 0) but live price_modal valid → keep live row,
                   log reason="bulk_invalid_fallback_live"
  3. quarantine  — both sources have invalid price_modal → write to quarantine/reconcile/,
                   NOT in reconciled output, log reason="both_sources_invalid"

agmarknet live rows with no bulk counterpart are always preserved (recent lag window).

Natural key: (district_canonical, market_name, crop_canonical, variety, grade_canonical, date)
district_canonical is required because market names are NOT unique across
Maharashtra. "Shivaji Market" exists in Pune, Kolhapur, and Ahilyanagar as
distinct APMC yards — omitting district would silently collapse unrelated
markets and corrupt data. Uses district_canonical (string, e.g. "Pune"),
not district_code (integer LGD), because canonical name is what connectors
write into clean rows.

grade_canonical is derived at reconcile-time via src/normalize/grade.py:
  agmarknet  → normalize_grade(row["grade"])
  data_gov_history → normalize_grade(row["grade_raw"])
Grade is a reconciler-time concern only; it is not added to clean Parquet
by the connectors.

Grade distribution context (measured 2026-04-21):
  agmarknet (live, single-day snapshot):
    Local 72%, Non-FAQ 21%, FAQ 7%
  data_gov_history (pre-2024 bulk fixture):
    FAQ ~100% (grading not recorded historically)
This asymmetry means cross-source collisions are predominantly FAQ↔FAQ.
Local and Non-FAQ rows from agmarknet rarely have a bulk counterpart —
they pass through as live-only rows. The original "~3% of collisions
differ only by grade" estimate could not be verified empirically because
no data_gov_history backfill has been run yet. Re-run this measurement
after the first full backfill.

Flag policy: rows where price_modal differs by > 5% between sources are
written to the reconcile log with flag_review=True for manual inspection.

Log path: data/reconcile/logs/run_date={run_date}/data_date={data_date}.jsonl
  run_date  — when the reconciler executed (outer partition, Hive-style)
  data_date — arrival_date of the rows being compared (inner filename)
This separates the two concerns that caused confusion in BaseConnector:
  "find all conflicts surfaced on Apr 20" → scan run_date=2026-04-20/
  "has this Apr 15 row been flagged repeatedly?" → grep data_date=2024-04-15
                                                     across multiple run_date= dirs
Written in append mode per file. Not written when dry_run=True.

Quarantine path: data/quarantine/reconcile/run_date={run_date}.parquet
Rows where both sources have invalid price_modal land here with
_quarantine_reasons and _quarantine_stage columns, same convention as
BaseConnector quarantine.
"""
from __future__ import annotations

import json
from datetime import date as date_type
from pathlib import Path

import pandas as pd

from src.config import PipelineConfig, get_config
from src.normalize.grade import normalize_grade

NATURAL_KEY: list[str] = ["district_canonical", "market_name", "crop_canonical", "variety", "grade_canonical", "date"]
PRICE_FLAG_THRESHOLD: float = 0.05  # flag_review when |hist - live| / live > 5%


def _is_valid_price(series: pd.Series) -> pd.Series:
    """True where value is numeric, > 0, and not null."""
    numeric = pd.to_numeric(series, errors="coerce")
    return numeric.notna() & (numeric > 0)


class PriceReconciler:
    def __init__(self, config: PipelineConfig | None = None) -> None:
        self.config = config or get_config()

    @property
    def log_root(self) -> Path:
        return self.config.data_root / "reconcile" / "logs"

    @property
    def quarantine_root(self) -> Path:
        return self.config.data_root / "quarantine" / "reconcile"

    # ------------------------------------------------------------------
    # Primary interface
    # ------------------------------------------------------------------

    def reconcile(
        self,
        agmarknet_df: pd.DataFrame,
        history_df: pd.DataFrame,
        run_date: date_type | None = None,
    ) -> pd.DataFrame:
        """
        Reconcile two price DataFrames (post-normalization clean output).

        Returns the reconciled DataFrame:
        - history_df rows with valid price win on natural key overlap
        - live rows win when bulk price is invalid (NULL/zero)
        - rows where both prices are invalid go to quarantine, NOT returned
        - agmarknet_df rows with no history counterpart are always kept

        Side effects (unless dry_run=True):
        - writes reconcile/logs/run_date={run_date}/data_date={data_date}.jsonl
        - writes quarantine/reconcile/run_date={run_date}.parquet if any rows quarantined
        """
        run_date = run_date or date_type.today()

        live = agmarknet_df.copy()
        hist = history_df.copy()

        # Normalise grade column name so both sides use 'grade_raw'
        if "grade" in live.columns and "grade_raw" not in live.columns:
            live = live.rename(columns={"grade": "grade_raw"})

        # Derive grade_canonical for natural key matching (reconciler-time only)
        if "grade_canonical" not in live.columns:
            live["grade_canonical"] = live.get("grade_raw", pd.Series(dtype=str)).map(normalize_grade).fillna("unspecified")
        if "grade_canonical" not in hist.columns:
            hist["grade_canonical"] = hist.get("grade_raw", pd.Series(dtype=str)).map(normalize_grade).fillna("unspecified")

        # Short-circuit on empty inputs
        if live.empty and hist.empty:
            return pd.DataFrame()
        if live.empty:
            return hist.reset_index(drop=True)
        if hist.empty:
            return live.reset_index(drop=True)

        # Validate natural key columns present in both
        missing_live = [c for c in NATURAL_KEY if c not in live.columns]
        missing_hist = [c for c in NATURAL_KEY if c not in hist.columns]
        if missing_live or missing_hist:
            raise ValueError(
                f"Natural key columns missing — live: {missing_live}, hist: {missing_hist}"
            )

        live_keys = self._key_series(live)
        hist_keys = self._key_series(hist)
        overlap = set(hist_keys) & set(live_keys)

        # Partition overlap into three buckets
        hist_win_rows, live_win_rows, quarantine_rows, log_entries = self._process_overlap(
            live, hist, live_keys, hist_keys, overlap
        )

        # Build output: hist-wins + live-wins + live-only (no history counterpart)
        live_only = live[~live_keys.isin(overlap)]
        parts = [p for p in [hist_win_rows, live_win_rows, live_only] if not p.empty]
        reconciled = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()

        if not self.config.dry_run:
            self._write_log(log_entries, run_date)
            if not quarantine_rows.empty:
                self._write_quarantine(quarantine_rows, run_date)

        return reconciled

    # ------------------------------------------------------------------
    # Pipeline stage entry point — reads clean Parquet from disk
    # ------------------------------------------------------------------

    def run(self, run_date: date_type | None = None) -> pd.DataFrame | None:
        """
        Pipeline stage entry point. Reads clean Parquet from both connectors
        for run_date and returns the reconciled DataFrame.

        Returns None if agmarknet clean data for run_date is absent.

        NOTE: BaseConnector._write_clean() partitions by run_date, not data
        arrival_date. This entry point works correctly for agmarknet (run_date
        == arrival_date). For historical backfill reconciliation, call
        reconcile() directly with pre-loaded DataFrames.
        """
        run_date = run_date or date_type.today()
        date_str = run_date.isoformat()

        agmarknet_dir = self.config.clean_root / "agmarknet" / f"date={date_str}"
        history_dir = self.config.clean_root / "data_gov_history"

        if not agmarknet_dir.exists():
            return None

        live_files = list(agmarknet_dir.glob("*.parquet"))
        if not live_files:
            return None

        live_df = pd.concat(
            [pd.read_parquet(f) for f in live_files], ignore_index=True
        )

        hist_files = (
            list(history_dir.glob("**/*.parquet"))
            if history_dir.exists()
            else []
        )
        hist_df = (
            pd.concat([pd.read_parquet(f) for f in hist_files], ignore_index=True)
            if hist_files
            else pd.DataFrame()
        )

        return self.reconcile(live_df, hist_df, run_date=run_date)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _key_series(df: pd.DataFrame) -> pd.Series:
        """Return a Series of tuples over NATURAL_KEY columns for set operations."""
        return df[NATURAL_KEY].apply(lambda r: tuple(r), axis=1)

    def _process_overlap(
        self,
        live: pd.DataFrame,
        hist: pd.DataFrame,
        live_keys: pd.Series,
        hist_keys: pd.Series,
        overlap: set,
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, list[dict]]:
        """
        Partition overlapping rows into three sets and build log entries.

        Returns (hist_win_rows, live_win_rows, quarantine_rows, log_entries).
        """
        if not overlap:
            empty = pd.DataFrame()
            return hist, empty, empty, []

        price_cols = [c for c in ("price_modal", "price_min", "price_max") if c in live.columns]
        overlap_live = live[live_keys.isin(overlap)][NATURAL_KEY + price_cols].copy()
        overlap_hist = hist[hist_keys.isin(overlap)][NATURAL_KEY + ["price_modal"]].copy()

        merged = overlap_live.merge(
            overlap_hist,
            on=NATURAL_KEY,
            suffixes=("_live", "_hist"),
        )

        modal_live_col = "price_modal_live" if "price_modal_live" in merged.columns else "price_modal"
        modal_hist_col = "price_modal_hist" if "price_modal_hist" in merged.columns else "price_modal"

        hist_valid = _is_valid_price(merged[modal_hist_col])
        live_valid = _is_valid_price(merged[modal_live_col])

        merged["_decision"] = "bulk_winner"
        merged.loc[~hist_valid & live_valid,  "_decision"] = "bulk_invalid_fallback_live"
        merged.loc[~hist_valid & ~live_valid, "_decision"] = "both_sources_invalid"

        pct_diff = (
            (pd.to_numeric(merged[modal_hist_col], errors="coerce")
             - pd.to_numeric(merged[modal_live_col], errors="coerce")).abs()
            / pd.to_numeric(merged[modal_live_col], errors="coerce").replace(0, float("nan"))
        )
        merged["_pct_diff"] = pct_diff
        merged["_flag_review"] = pct_diff > PRICE_FLAG_THRESHOLD

        # Build key sets per decision
        bulk_win_keys  = set(merged.loc[merged["_decision"] == "bulk_winner",  NATURAL_KEY].apply(tuple, axis=1))
        live_win_keys  = set(merged.loc[merged["_decision"] == "bulk_invalid_fallback_live", NATURAL_KEY].apply(tuple, axis=1))
        quarantine_keys = set(merged.loc[merged["_decision"] == "both_sources_invalid", NATURAL_KEY].apply(tuple, axis=1))

        # Rows for each bucket (use hist rows for bulk_winner, live rows for live_winner)
        hist_win_rows = hist[hist_keys.isin(bulk_win_keys | (set(hist_keys) - overlap))].copy()
        live_win_rows = live[live_keys.isin(live_win_keys)].copy()

        # Quarantine: merge both sources' data, add metadata columns
        q_live = live[live_keys.isin(quarantine_keys)].copy()
        q_hist = hist[hist_keys.isin(quarantine_keys)][NATURAL_KEY + ["price_modal"]].copy()
        if not q_live.empty and not q_hist.empty:
            quarantine_rows = q_live.merge(q_hist, on=NATURAL_KEY, suffixes=("_live", "_hist"))
        elif not q_live.empty:
            quarantine_rows = q_live.copy()
        else:
            quarantine_rows = pd.DataFrame()

        if not quarantine_rows.empty:
            quarantine_rows["_quarantine_reasons"] = [["both_sources_invalid_price"]] * len(quarantine_rows)
            quarantine_rows["_quarantine_stage"] = "reconcile"

        log_entries = self._build_log_entries(merged)
        return hist_win_rows, live_win_rows, quarantine_rows, log_entries

    def _build_log_entries(self, merged: pd.DataFrame) -> list[dict]:
        """Build log entry dicts from the merged overlap DataFrame."""
        def _safe_float(val) -> float | None:
            try:
                f = float(val)
                return None if pd.isna(f) else f
            except (TypeError, ValueError):
                return None

        def _fmt_date(val) -> str:
            if hasattr(val, "date"):
                return val.date().isoformat()
            return str(val)[:10]

        modal_live_col = "price_modal_live" if "price_modal_live" in merged.columns else "price_modal"
        modal_hist_col = "price_modal_hist" if "price_modal_hist" in merged.columns else "price_modal"

        entries = []
        for _, row in merged.iterrows():
            pct = row["_pct_diff"]
            entries.append({
                "district_canonical": row["district_canonical"],
                "market_name":        row["market_name"],
                "crop_canonical":     row["crop_canonical"],
                "variety":            row["variety"],
                "date":               _fmt_date(row["date"]),
                "decision":           row["_decision"],
                "reason":             row["_decision"],
                "price_modal_live":   _safe_float(row.get(modal_live_col)),
                "price_modal_hist":   _safe_float(row.get(modal_hist_col)),
                "pct_diff":           round(float(pct), 4) if not pd.isna(pct) else None,
                "flag_review":        bool(row["_flag_review"]) if not pd.isna(row["_flag_review"]) else False,
            })
        return entries

    def _write_log(self, entries: list[dict], run_date: date_type) -> None:
        """
        Write log entries grouped by data_date.

        Path: log_root/run_date={run_date}/data_date={data_date}.jsonl
        Opened in append mode so repeated reconciler runs accumulate entries
        without overwriting earlier conflict history for the same data_date.
        """
        if not entries:
            return

        by_data_date: dict[str, list[dict]] = {}
        for entry in entries:
            by_data_date.setdefault(entry["date"], []).append(entry)

        run_dir = self.log_root / f"run_date={run_date.isoformat()}"
        run_dir.mkdir(parents=True, exist_ok=True)

        for data_date_str, date_entries in by_data_date.items():
            log_path = run_dir / f"data_date={data_date_str}.jsonl"
            with log_path.open("a", encoding="utf-8") as fh:
                for entry in date_entries:
                    fh.write(json.dumps(entry, default=str) + "\n")

    def _write_quarantine(self, quarantine_df: pd.DataFrame, run_date: date_type) -> None:
        """Write invalid-price rows to quarantine/reconcile/run_date={run_date}.parquet."""
        if quarantine_df.empty:
            return
        out_path = self.quarantine_root / f"run_date={run_date.isoformat()}.parquet"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        quarantine_df.to_parquet(out_path, index=False)

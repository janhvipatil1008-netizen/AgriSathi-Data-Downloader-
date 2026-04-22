"""Layer 7: Deduplication — within-run and against existing clean layer."""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def run(
    df: pd.DataFrame,
    source_name: str,
    dedup_key: list[str],
    existing_clean_path: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if df.empty:
        return df, pd.DataFrame()

    quarantine_mask = pd.Series(False, index=df.index)
    reasons: dict[int, list[str]] = {i: [] for i in df.index}

    effective_key = [k for k in dedup_key if k in df.columns]

    # Within-run deduplication
    if effective_key:
        dup_mask = df.duplicated(subset=effective_key, keep="first")
        for idx in df.index[dup_mask]:
            quarantine_mask[idx] = True
            reasons[idx].append("within_run_duplicate")

    # Against existing clean layer (idempotency)
    if existing_clean_path and effective_key and existing_clean_path.exists():
        try:
            existing = pd.read_parquet(existing_clean_path, columns=effective_key)
            existing["_exists"] = True
            merged = df[effective_key].merge(existing, on=effective_key, how="left")
            already_exists = merged["_exists"].fillna(False).astype(bool)
            for idx in df.index[already_exists.values]:
                if not quarantine_mask[idx]:  # don't double-flag
                    quarantine_mask[idx] = True
                    reasons[idx].append("already_in_clean_layer")
        except Exception:
            pass  # if we can't read existing clean layer, skip idempotency check

    quarantine_df = df[quarantine_mask].copy()
    quarantine_df["_quarantine_reasons"] = [reasons[i] for i in quarantine_df.index]
    clean_df = df[~quarantine_mask].copy()
    return clean_df, quarantine_df

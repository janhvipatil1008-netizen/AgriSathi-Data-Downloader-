"""Layer 2: Null / completeness policy."""
from __future__ import annotations

import pandas as pd

# Critical: null in any of these → quarantine the row
CRITICAL_COLUMNS = {"district_canonical", "crop_canonical", "price_modal", "date"}

# Required: if >50% of the column is null, quarantine all null rows
REQUIRED_COLUMNS = {"market_name", "variety"}


def run(df: pd.DataFrame, source_name: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    if df.empty:
        return df, pd.DataFrame()

    quarantine_mask = pd.Series(False, index=df.index)
    reasons: dict[int, list[str]] = {i: [] for i in df.index}

    for col in CRITICAL_COLUMNS:
        if col not in df.columns:
            continue
        null_mask = df[col].isna()
        for idx in df.index[null_mask]:
            quarantine_mask[idx] = True
            reasons[idx].append(f"null_{col}")

    for col in REQUIRED_COLUMNS:
        if col not in df.columns:
            continue
        null_frac = df[col].isna().mean()
        if null_frac > 0.5:
            null_mask = df[col].isna()
            for idx in df.index[null_mask]:
                quarantine_mask[idx] = True
                reasons[idx].append(f"null_{col}")

    quarantine_df = df[quarantine_mask].copy()
    quarantine_df["_quarantine_reasons"] = [reasons[i] for i in quarantine_df.index]
    clean_df = df[~quarantine_mask].copy()
    return clean_df, quarantine_df

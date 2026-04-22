"""Layer 3: Domain range checks."""
from __future__ import annotations

import pandas as pd

RANGE_RULES: dict[str, tuple[float, float]] = {
    "price_modal": (0.0, 1_000_000.0),
    "price_min": (0.0, 1_000_000.0),
    "price_max": (0.0, 1_000_000.0),
    "arrivals_tonnes": (0.0, 100_000.0),
    "latitude": (15.6, 22.1),
    "longitude": (72.6, 80.9),
    "rainfall_mm": (0.0, 1_000.0),
    "temperature_max_c": (-5.0, 55.0),
    "temperature_min_c": (-5.0, 55.0),
}


def run(df: pd.DataFrame, source_name: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    if df.empty:
        return df, pd.DataFrame()

    quarantine_mask = pd.Series(False, index=df.index)
    reasons: dict[int, list[str]] = {i: [] for i in df.index}

    for col, (lo, hi) in RANGE_RULES.items():
        if col not in df.columns:
            continue
        numeric = pd.to_numeric(df[col], errors="coerce")
        bad = numeric.notna() & ((numeric <= lo) | (numeric > hi))
        for idx in df.index[bad]:
            quarantine_mask[idx] = True
            reasons[idx].append(f"range_violation_{col}")

    quarantine_df = df[quarantine_mask].copy()
    quarantine_df["_quarantine_reasons"] = [reasons[i] for i in quarantine_df.index]
    clean_df = df[~quarantine_mask].copy()
    return clean_df, quarantine_df

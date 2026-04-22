"""Layer 4: Foreign-key checks against canonical reference sets."""
from __future__ import annotations

import pandas as pd

from src.normalize.tables import CROP_CANONICAL, DISTRICT_CANONICAL, SEASON_CANONICAL


def run(df: pd.DataFrame, source_name: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    if df.empty:
        return df, pd.DataFrame()

    quarantine_mask = pd.Series(False, index=df.index)
    reasons: dict[int, list[str]] = {i: [] for i in df.index}

    checks = [
        ("district_canonical", DISTRICT_CANONICAL, "invalid_district_canonical"),
        ("crop_canonical", CROP_CANONICAL, "invalid_crop_canonical"),
        ("season_canonical", SEASON_CANONICAL, "invalid_season_canonical"),
    ]

    for col, valid_set, reason_code in checks:
        if col not in df.columns:
            continue
        bad = df[col].notna() & ~df[col].isin(valid_set)
        for idx in df.index[bad]:
            quarantine_mask[idx] = True
            reasons[idx].append(reason_code)

    quarantine_df = df[quarantine_mask].copy()
    quarantine_df["_quarantine_reasons"] = [reasons[i] for i in quarantine_df.index]
    clean_df = df[~quarantine_mask].copy()
    return clean_df, quarantine_df

"""Layer 5: Temporal validation."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

from src.logging_setup import get_logger

_logger = get_logger("validate.layer5")
_EARLIEST_VALID = datetime(2000, 1, 1, tzinfo=timezone.utc)
_STALE_TIER1_DAYS = 3


def run(
    df: pd.DataFrame,
    source_name: str,
    tier: int = 1,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if df.empty or "date" not in df.columns:
        return df, pd.DataFrame()

    now = datetime.now(timezone.utc)
    future_cutoff = now + timedelta(days=1)

    quarantine_mask = pd.Series(False, index=df.index)
    reasons: dict[int, list[str]] = {i: [] for i in df.index}

    dates = pd.to_datetime(df["date"], errors="coerce", utc=True)

    future = dates > future_cutoff
    too_old = dates < _EARLIEST_VALID

    for idx in df.index[future]:
        quarantine_mask[idx] = True
        reasons[idx].append("future_date")

    for idx in df.index[too_old]:
        quarantine_mask[idx] = True
        reasons[idx].append("implausible_historical_date")

    if tier == 1:
        stale_cutoff = now - timedelta(days=_STALE_TIER1_DAYS)
        stale = dates.notna() & (dates < stale_cutoff) & ~future & ~too_old
        if stale.any():
            _logger.warning(
                "validate.stale_tier1_data",
                count=int(stale.sum()),
                source=source_name,
            )

    quarantine_df = df[quarantine_mask].copy()
    quarantine_df["_quarantine_reasons"] = [reasons[i] for i in quarantine_df.index]
    clean_df = df[~quarantine_mask].copy()
    return clean_df, quarantine_df

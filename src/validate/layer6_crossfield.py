"""Layer 6: Cross-field consistency checks."""
from __future__ import annotations

import pandas as pd

from src.logging_setup import get_logger
from src.normalize.tables import CROP_SEASON_MAP

_logger = get_logger("validate.layer6")


def run(df: pd.DataFrame, source_name: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    if df.empty:
        return df, pd.DataFrame()

    quarantine_mask = pd.Series(False, index=df.index)
    reasons: dict[int, list[str]] = {i: [] for i in df.index}

    # price_min <= price_modal <= price_max
    has_prices = {"price_min", "price_max", "price_modal"}.issubset(df.columns)
    if has_prices:
        p_min = pd.to_numeric(df["price_min"], errors="coerce")
        p_modal = pd.to_numeric(df["price_modal"], errors="coerce")
        p_max = pd.to_numeric(df["price_max"], errors="coerce")

        ordering_violation = (
            (p_min.notna() & p_modal.notna() & (p_min > p_modal))
            | (p_modal.notna() & p_max.notna() & (p_modal > p_max))
        )
        for idx in df.index[ordering_violation]:
            quarantine_mask[idx] = True
            reasons[idx].append("price_ordering_violation")

    # season/date/crop consistency (warning only, not quarantine)
    has_season_check = {"season_canonical", "date", "crop_canonical"}.issubset(df.columns)
    if has_season_check:
        for idx, row in df.iterrows():
            crop = row.get("crop_canonical")
            season = row.get("season_canonical")
            if not crop or not season:
                continue
            expected_season = CROP_SEASON_MAP.get(str(crop).lower())
            if expected_season and expected_season != season:
                _logger.warning(
                    "validate.season_date_crop_inconsistency",
                    crop=crop,
                    season_in_data=season,
                    season_expected=expected_season,
                )

    quarantine_df = df[quarantine_mask].copy()
    quarantine_df["_quarantine_reasons"] = [reasons[i] for i in quarantine_df.index]
    clean_df = df[~quarantine_mask].copy()
    return clean_df, quarantine_df

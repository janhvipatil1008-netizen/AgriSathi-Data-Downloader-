from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from src.config import PipelineConfig
from src.normalize.crop import CropNormalizer
from src.normalize.district import DistrictNormalizer
from src.normalize.season import SeasonNormalizer
from src.normalize.unit import UnitNormalizer

_QUARANTINE_META_COLS = [
    "_quarantine_reasons",
    "_quarantine_stage",
    "_quarantine_at",
    "_run_id",
    "_source",
]


def normalize_all(
    df: pd.DataFrame,
    source_name: str,
    config: PipelineConfig,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Apply district, crop, season, and unit normalisers to df.
    Returns (clean_df, quarantine_df).
    Rows where any required normalisation is 'unmatched' go to quarantine.
    """
    if df.empty:
        return df.copy(), pd.DataFrame()

    df = df.copy()
    threshold = config.fuzzy_match_threshold
    quarantine_flags: pd.Series = pd.Series(False, index=df.index)
    quarantine_reasons: dict[int, list[str]] = {i: [] for i in df.index}

    # --- District ---
    if "district_raw" in df.columns:
        dist_norm = DistrictNormalizer(threshold=threshold)
        dist_results = dist_norm.normalize_series(df["district_raw"])
        df["district_canonical"] = dist_results["canonical"].values
        df["district_match_score"] = dist_results["match_score"].values
        df["district_match_method"] = dist_results["match_method"].values
        unmatched = dist_results["match_method"] == "unmatched"
        for idx in df.index[unmatched.values]:
            quarantine_flags[idx] = True
            quarantine_reasons[idx].append("district_unmatched")

    # --- Crop ---
    if "commodity_raw" in df.columns:
        crop_norm = CropNormalizer(threshold=threshold)
        crop_results = crop_norm.normalize_series(df["commodity_raw"])
        df["crop_canonical"] = crop_results["canonical"].values
        df["crop_match_score"] = crop_results["match_score"].values
        df["crop_match_method"] = crop_results["match_method"].values
        unmatched = crop_results["match_method"] == "unmatched"
        for idx in df.index[unmatched.values]:
            quarantine_flags[idx] = True
            quarantine_reasons[idx].append("crop_unmatched")

    # --- Season ---
    season_norm = SeasonNormalizer(threshold=threshold)
    if "season_raw" in df.columns:
        season_results = season_norm.normalize_series(df["season_raw"])
        df["season_canonical"] = season_results["canonical"].values
    elif "date" in df.columns and "crop_canonical" in df.columns:
        seasons = []
        for _, row in df.iterrows():
            dt = row["date"]
            crop = row.get("crop_canonical")
            if hasattr(dt, "date"):
                dt = dt.date()
            result = season_norm.infer_from_date(dt, crop)
            seasons.append(result.canonical_value)
        df["season_canonical"] = seasons
    else:
        df["season_canonical"] = None

    # --- Unit ---
    unit_norm = UnitNormalizer()
    if "unit_raw" in df.columns:
        unit_results = unit_norm.normalize_series(df["unit_raw"])
        df["unit_canonical"] = [r.canonical_unit for r in unit_results]
        df["unit_conversion_factor"] = [r.conversion_factor for r in unit_results]
        # Derive price_per_kg if price_modal exists
        if "price_modal" in df.columns:
            factors = pd.Series([r.conversion_factor for r in unit_results], index=df.index)
            df["price_modal_per_kg"] = df["price_modal"] / factors
        for i, (idx, r) in enumerate(zip(df.index, unit_results)):
            if r.match_method == "unmatched":
                quarantine_reasons[idx].append("unit_unmatched")
    else:
        df["unit_canonical"] = "kg"
        df["unit_conversion_factor"] = 1.0

    # --- Split ---
    now = datetime.now(timezone.utc).isoformat()
    df["_quarantine_reasons"] = [quarantine_reasons[i] for i in df.index]

    quarantine_mask = quarantine_flags
    quarantine_df = df[quarantine_mask].copy()
    clean_df = df[~quarantine_mask].copy()

    if not quarantine_df.empty:
        quarantine_df["_quarantine_stage"] = "normalize"
        quarantine_df["_quarantine_at"] = now
        quarantine_df["_source"] = source_name

    clean_df = clean_df.drop(columns=["_quarantine_reasons"], errors="ignore")

    return clean_df, quarantine_df

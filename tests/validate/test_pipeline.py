from __future__ import annotations

import pandas as pd
import pytest

from src.config import PipelineConfig
from src.normalize.pipeline import normalize_all
from src.validate.pipeline import run_all_layers


@pytest.fixture()
def cfg(tmp_path) -> PipelineConfig:
    return PipelineConfig(data_root=tmp_path / "data", dry_run=True, log_level="WARNING")


def test_valid_rows_pass_all_layers(cfg: PipelineConfig, sample_agmarknet_df: pd.DataFrame):
    clean_norm, _ = normalize_all(sample_agmarknet_df, "agmarknet", cfg)
    result = run_all_layers(clean_norm, "agmarknet", dedup_key=["date", "district_canonical", "crop_canonical"], config=cfg)
    assert result.passed
    assert not result.clean_df.empty
    assert "layer1_schema" in result.report


def test_price_ordering_violation_quarantined(cfg: PipelineConfig):
    df = pd.DataFrame({
        "district_canonical": ["Pune"],
        "crop_canonical": ["onion"],
        "season_canonical": ["rabi"],
        "market_name": ["Pune"],
        "variety": ["Local"],
        "date": pd.to_datetime(["2026-04-18"]),
        "price_min": [1200.0],    # min > modal — violation
        "price_max": [1500.0],
        "price_modal": [1000.0],
        "_fetched_at": pd.to_datetime(["2026-04-18T10:00:00Z"], utc=True),
    })
    result = run_all_layers(df, "agmarknet", dedup_key=[], config=cfg)
    assert len(result.quarantine_df) == 1
    reasons = result.quarantine_df.iloc[0]["_quarantine_reasons"]
    assert "price_ordering_violation" in reasons


def test_future_date_quarantined(cfg: PipelineConfig):
    df = pd.DataFrame({
        "district_canonical": ["Pune"],
        "crop_canonical": ["onion"],
        "season_canonical": ["rabi"],
        "market_name": ["Pune"],
        "variety": ["Local"],
        "date": pd.to_datetime(["2099-01-01"]),    # far future
        "price_min": [800.0],
        "price_max": [1200.0],
        "price_modal": [1000.0],
        "_fetched_at": pd.to_datetime(["2026-04-18T10:00:00Z"], utc=True),
    })
    result = run_all_layers(df, "agmarknet", dedup_key=[], config=cfg)
    assert len(result.quarantine_df) >= 1
    reasons = result.quarantine_df.iloc[0]["_quarantine_reasons"]
    assert "future_date" in reasons


def test_within_run_duplicates_quarantined(cfg: PipelineConfig):
    row = {
        "district_canonical": "Pune",
        "crop_canonical": "onion",
        "season_canonical": "rabi",
        "market_name": "Pune",
        "variety": "Local",
        "date": pd.Timestamp("2026-04-18"),
        "price_min": 800.0,
        "price_max": 1200.0,
        "price_modal": 1000.0,
        "_fetched_at": pd.Timestamp("2026-04-18T10:00:00Z", tz="UTC"),
    }
    df = pd.DataFrame([row, row])  # exact duplicate
    dedup_key = ["date", "district_canonical", "market_name", "crop_canonical", "variety"]
    result = run_all_layers(df, "agmarknet", dedup_key=dedup_key, config=cfg)
    assert len(result.quarantine_df) == 1
    assert "within_run_duplicate" in result.quarantine_df.iloc[0]["_quarantine_reasons"]


def test_empty_df_returns_passed(cfg: PipelineConfig):
    result = run_all_layers(pd.DataFrame(), "agmarknet", dedup_key=[], config=cfg)
    assert result.passed
    assert result.clean_df.empty

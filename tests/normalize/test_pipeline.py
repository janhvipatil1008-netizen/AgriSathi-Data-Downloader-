from __future__ import annotations

import pandas as pd
import pytest

from src.config import PipelineConfig
from src.normalize.pipeline import normalize_all


@pytest.fixture()
def cfg(tmp_path) -> PipelineConfig:
    return PipelineConfig(data_root=tmp_path / "data", dry_run=True, log_level="WARNING")


def test_known_rows_go_to_clean(cfg: PipelineConfig, sample_agmarknet_df: pd.DataFrame):
    clean, quarantine = normalize_all(sample_agmarknet_df, "agmarknet", cfg)
    assert len(clean) == 3
    assert quarantine.empty
    assert "district_canonical" in clean.columns
    assert "crop_canonical" in clean.columns


def test_unknown_district_goes_to_quarantine(cfg: PipelineConfig):
    df = pd.DataFrame({
        "district_raw": ["ZZZFakeDistrict"],
        "commodity_raw": ["onion"],
        "date": pd.to_datetime(["2026-04-18"]),
        "price_modal": [1000.0],
        "unit_raw": ["quintal"],
        "_fetch_url": ["http://test"],
        "_fetched_at": pd.to_datetime(["2026-04-18T10:00:00Z"], utc=True),
    })
    clean, quarantine = normalize_all(df, "agmarknet", cfg)
    assert len(quarantine) == 1
    assert "district_unmatched" in quarantine.iloc[0]["_quarantine_reasons"]
    assert clean.empty


def test_unknown_crop_goes_to_quarantine(cfg: PipelineConfig):
    df = pd.DataFrame({
        "district_raw": ["Pune"],
        "commodity_raw": ["ZZZFakeCrop"],
        "date": pd.to_datetime(["2026-04-18"]),
        "price_modal": [1000.0],
        "unit_raw": ["quintal"],
        "_fetch_url": ["http://test"],
        "_fetched_at": pd.to_datetime(["2026-04-18T10:00:00Z"], utc=True),
    })
    clean, quarantine = normalize_all(df, "agmarknet", cfg)
    assert len(quarantine) == 1
    assert "crop_unmatched" in quarantine.iloc[0]["_quarantine_reasons"]


def test_price_per_kg_derived(cfg: PipelineConfig, sample_agmarknet_df: pd.DataFrame):
    clean, _ = normalize_all(sample_agmarknet_df, "agmarknet", cfg)
    assert "price_modal_per_kg" in clean.columns
    # quintal = 100 kg, so 1000 INR/quintal → 10 INR/kg
    assert abs(clean.iloc[0]["price_modal_per_kg"] - 10.0) < 0.01


def test_empty_df_returns_empty(cfg: PipelineConfig):
    empty = pd.DataFrame()
    clean, quarantine = normalize_all(empty, "agmarknet", cfg)
    assert clean.empty
    assert quarantine.empty

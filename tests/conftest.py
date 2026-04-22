from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.config import PipelineConfig, reset_config


@pytest.fixture()
def tmp_config(tmp_path: Path) -> PipelineConfig:
    """PipelineConfig pointing at a temp dir — injected into connectors/tests."""
    reset_config()
    cfg = PipelineConfig(
        data_root=tmp_path / "data",
        manifests_root=tmp_path / "manifests",
        log_level="WARNING",
        dry_run=True,
    )
    return cfg


@pytest.fixture()
def agmarknet_fixture_bytes() -> bytes:
    fixture = Path(__file__).parent / "fixtures" / "agmarknet_response.json"
    return fixture.read_bytes()


@pytest.fixture()
def sample_agmarknet_df() -> pd.DataFrame:
    """Pre-parsed AgMarkNet DataFrame (post-parse, pre-normalise)."""
    return pd.DataFrame({
        "district_raw": ["Pune", "Nashik", "Nagpur"],
        "market_name": ["Pune", "Lasalgaon", "Nagpur"],
        "commodity_raw": ["Onion", "Onion", "Tomato"],
        "variety": ["Local", "Red", "Local"],
        "date": pd.to_datetime(["2026-04-18", "2026-04-18", "2026-04-18"]),
        "price_min": [800.0, 750.0, 500.0],
        "price_max": [1200.0, 1100.0, 900.0],
        "price_modal": [1000.0, 950.0, 700.0],
        "unit_raw": ["quintal", "quintal", "quintal"],
        "_fetch_url": ["http://test"] * 3,
        "_fetched_at": pd.to_datetime(["2026-04-18T10:00:00Z"] * 3, utc=True),
    })

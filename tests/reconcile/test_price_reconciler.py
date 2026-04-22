from __future__ import annotations

import json
from datetime import date as date_type
from pathlib import Path

import pandas as pd
import pytest

from src.config import PipelineConfig
from src.normalize.grade import normalize_grade
from src.reconcile.price_reconciler import NATURAL_KEY, PRICE_FLAG_THRESHOLD, PriceReconciler

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_DATE = pd.Timestamp("2024-01-15")


def _live_row(
    market: str = "Pune",
    crop: str = "onion",
    variety: str = "Local",
    date: pd.Timestamp = _DATE,
    price_modal: float = 1000.0,
    price_min: float = 900.0,
    price_max: float = 1100.0,
    district: str = "Pune",
    grade: str = "FAQ",
) -> dict:
    """agmarknet-style row (uses 'grade', not 'grade_raw')."""
    return {
        "district_canonical": district,
        "market_name": market,
        "crop_canonical": crop,
        "variety": variety,
        "date": date,
        "price_modal": price_modal,
        "price_min": price_min,
        "price_max": price_max,
        "grade": grade,
    }


def _hist_row(
    market: str = "Pune",
    crop: str = "onion",
    variety: str = "Local",
    date: pd.Timestamp = _DATE,
    price_modal: float = 1000.0,
    price_min: float = 900.0,
    price_max: float = 1100.0,
    district: str = "Pune",
    grade_raw: str = "FAQ",
) -> dict:
    """data_gov_history-style row (uses 'grade_raw', not 'grade')."""
    return {
        "district_canonical": district,
        "market_name": market,
        "crop_canonical": crop,
        "variety": variety,
        "date": date,
        "price_modal": price_modal,
        "price_min": price_min,
        "price_max": price_max,
        "grade_raw": grade_raw,
        "commodity_code": "78",
    }


@pytest.fixture
def reconciler(tmp_path: Path) -> PriceReconciler:
    cfg = PipelineConfig(
        data_root=tmp_path / "data",
        dry_run=True,
        log_level="WARNING",
    )
    return PriceReconciler(config=cfg)


@pytest.fixture
def reconciler_live(tmp_path: Path) -> PriceReconciler:
    """Reconciler with dry_run=False so log files are written."""
    cfg = PipelineConfig(
        data_root=tmp_path / "data",
        dry_run=False,
        log_level="WARNING",
    )
    return PriceReconciler(config=cfg)


# ---------------------------------------------------------------------------
# Output shape tests
# ---------------------------------------------------------------------------

def test_no_overlap_keeps_all_rows(reconciler: PriceReconciler) -> None:
    live = pd.DataFrame([_live_row(market="Pune", crop="onion")])
    hist = pd.DataFrame([_hist_row(market="Nagpur", crop="tomato")])
    result = reconciler.reconcile(live, hist)
    assert len(result) == 2


def test_overlap_history_row_wins(reconciler: PriceReconciler) -> None:
    live = pd.DataFrame([_live_row(price_modal=1000.0)])
    hist = pd.DataFrame([_hist_row(price_modal=1100.0)])
    result = reconciler.reconcile(live, hist)
    assert len(result) == 1
    assert float(result["price_modal"].iloc[0]) == 1100.0


def test_live_only_row_preserved(reconciler: PriceReconciler) -> None:
    """A live row with no history match is kept in the output."""
    live = pd.DataFrame([
        _live_row(market="Pune",  crop="onion",   price_modal=1000.0),
        _live_row(market="Latur", crop="soybean", price_modal=5000.0),
    ])
    hist = pd.DataFrame([_hist_row(market="Pune", crop="onion", price_modal=1050.0)])
    result = reconciler.reconcile(live, hist)
    assert len(result) == 2
    latur = result[result["market_name"] == "Latur"]
    assert len(latur) == 1
    assert float(latur["price_modal"].iloc[0]) == 5000.0


def test_history_only_row_preserved(reconciler: PriceReconciler) -> None:
    """History rows with no live counterpart are kept."""
    live = pd.DataFrame(columns=list(_live_row().keys()))
    hist = pd.DataFrame([_hist_row()])
    result = reconciler.reconcile(live, hist)
    assert len(result) == 1


def test_multiple_overlap_only_hist_rows_in_output(reconciler: PriceReconciler) -> None:
    live = pd.DataFrame([
        _live_row(market="Pune",   crop="onion",  price_modal=1000.0),
        _live_row(market="Nagpur", crop="tomato", price_modal=800.0),
    ])
    hist = pd.DataFrame([
        _hist_row(market="Pune",   crop="onion",  price_modal=1050.0),
        _hist_row(market="Nagpur", crop="tomato", price_modal=850.0),
    ])
    result = reconciler.reconcile(live, hist)
    assert len(result) == 2
    # hist prices win
    pune = result[result["market_name"] == "Pune"]
    assert float(pune["price_modal"].iloc[0]) == 1050.0


# ---------------------------------------------------------------------------
# Empty input handling
# ---------------------------------------------------------------------------

def test_empty_agmarknet_returns_history(reconciler: PriceReconciler) -> None:
    live = pd.DataFrame()
    hist = pd.DataFrame([_hist_row()])
    result = reconciler.reconcile(live, hist)
    assert len(result) == 1


def test_empty_history_returns_live(reconciler: PriceReconciler) -> None:
    live = pd.DataFrame([_live_row()])
    hist = pd.DataFrame()
    result = reconciler.reconcile(live, hist)
    assert len(result) == 1


def test_both_empty_returns_empty(reconciler: PriceReconciler) -> None:
    result = reconciler.reconcile(pd.DataFrame(), pd.DataFrame())
    assert result.empty


# ---------------------------------------------------------------------------
# Grade column normalisation
# ---------------------------------------------------------------------------

def test_grade_column_renamed_does_not_crash(reconciler: PriceReconciler) -> None:
    """agmarknet 'grade' is renamed to 'grade_raw' internally — must not raise."""
    live = pd.DataFrame([_live_row()])
    assert "grade" in live.columns
    hist = pd.DataFrame([_hist_row()])
    assert "grade_raw" in hist.columns
    result = reconciler.reconcile(live, hist)
    assert len(result) >= 1


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------

def test_missing_natural_key_raises(reconciler: PriceReconciler) -> None:
    live = pd.DataFrame([{"market_name": "Pune", "price_modal": 1000.0}])
    hist = pd.DataFrame([_hist_row()])
    with pytest.raises(ValueError, match="Natural key columns missing"):
        reconciler.reconcile(live, hist)


# ---------------------------------------------------------------------------
# Log path helper
# ---------------------------------------------------------------------------

def _log_path(r: PriceReconciler, run_date: str, data_date: str | None = None) -> Path:
    """Construct expected log path for a given run_date and data_date."""
    return r.log_root / f"run_date={run_date}" / f"data_date={data_date or run_date}.jsonl"


# ---------------------------------------------------------------------------
# Log — dry_run suppresses write
# ---------------------------------------------------------------------------

def test_log_not_written_in_dry_run(reconciler: PriceReconciler) -> None:
    live = pd.DataFrame([_live_row(price_modal=1000.0)])
    hist = pd.DataFrame([_hist_row(price_modal=1100.0)])
    reconciler.reconcile(live, hist, run_date=date_type(2024, 1, 15))
    assert not reconciler.log_root.exists()


# ---------------------------------------------------------------------------
# Log — content and structure
# ---------------------------------------------------------------------------

def test_log_written_on_overlap(reconciler_live: PriceReconciler) -> None:
    live = pd.DataFrame([_live_row(price_modal=1000.0)])
    hist = pd.DataFrame([_hist_row(price_modal=1100.0)])
    reconciler_live.reconcile(live, hist, run_date=date_type(2024, 1, 15))
    lp = _log_path(reconciler_live, "2024-01-15")
    assert lp.exists()
    entry = json.loads(lp.read_text().strip())
    assert entry["decision"] == "bulk_winner"
    assert entry["market_name"] == "Pune"
    assert entry["crop_canonical"] == "onion"
    assert entry["district_canonical"] == "Pune"


def test_log_contains_both_prices(reconciler_live: PriceReconciler) -> None:
    live = pd.DataFrame([_live_row(price_modal=1000.0)])
    hist = pd.DataFrame([_hist_row(price_modal=1200.0)])
    reconciler_live.reconcile(live, hist, run_date=date_type(2024, 1, 15))
    entry = json.loads(_log_path(reconciler_live, "2024-01-15").read_text().strip())
    assert entry["price_modal_live"] == pytest.approx(1000.0)
    assert entry["price_modal_hist"] == pytest.approx(1200.0)


def test_pct_diff_computed_correctly(reconciler_live: PriceReconciler) -> None:
    live = pd.DataFrame([_live_row(price_modal=1000.0)])
    hist = pd.DataFrame([_hist_row(price_modal=1200.0)])
    reconciler_live.reconcile(live, hist, run_date=date_type(2024, 1, 15))
    entry = json.loads(_log_path(reconciler_live, "2024-01-15").read_text().strip())
    assert entry["pct_diff"] == pytest.approx(0.20, abs=0.001)


def test_flag_review_true_above_threshold(reconciler_live: PriceReconciler) -> None:
    """6% diff → flag_review=True."""
    live = pd.DataFrame([_live_row(price_modal=1000.0)])
    hist = pd.DataFrame([_hist_row(price_modal=1060.0)])
    reconciler_live.reconcile(live, hist, run_date=date_type(2024, 1, 15))
    entry = json.loads(_log_path(reconciler_live, "2024-01-15").read_text().strip())
    assert entry["flag_review"] is True


def test_flag_review_false_below_threshold(reconciler_live: PriceReconciler) -> None:
    """3% diff → flag_review=False."""
    live = pd.DataFrame([_live_row(price_modal=1000.0)])
    hist = pd.DataFrame([_hist_row(price_modal=1030.0)])
    reconciler_live.reconcile(live, hist, run_date=date_type(2024, 1, 15))
    entry = json.loads(_log_path(reconciler_live, "2024-01-15").read_text().strip())
    assert entry["flag_review"] is False


def test_exact_price_match_no_flag(reconciler_live: PriceReconciler) -> None:
    live = pd.DataFrame([_live_row(price_modal=1000.0)])
    hist = pd.DataFrame([_hist_row(price_modal=1000.0)])
    reconciler_live.reconcile(live, hist, run_date=date_type(2024, 1, 15))
    entry = json.loads(_log_path(reconciler_live, "2024-01-15").read_text().strip())
    assert entry["flag_review"] is False
    assert entry["pct_diff"] == pytest.approx(0.0)


def test_multiple_overlap_rows_all_logged(reconciler_live: PriceReconciler) -> None:
    live = pd.DataFrame([
        _live_row(market="Pune",   crop="onion",  price_modal=1000.0),
        _live_row(market="Nagpur", crop="tomato", price_modal=800.0, district="Nagpur"),
    ])
    hist = pd.DataFrame([
        _hist_row(market="Pune",   crop="onion",  price_modal=1050.0),
        _hist_row(market="Nagpur", crop="tomato", price_modal=900.0, district="Nagpur"),
    ])
    reconciler_live.reconcile(live, hist, run_date=date_type(2024, 1, 15))
    lines = _log_path(reconciler_live, "2024-01-15").read_text().strip().split("\n")
    assert len(lines) == 2


def test_no_overlap_no_log_dir(reconciler_live: PriceReconciler) -> None:
    """No overlapping rows → run_date partition directory not created."""
    live = pd.DataFrame([_live_row(market="Pune",   crop="onion")])
    hist = pd.DataFrame([_hist_row(market="Nagpur", crop="tomato")])
    reconciler_live.reconcile(live, hist, run_date=date_type(2024, 1, 15))
    assert not (reconciler_live.log_root / "run_date=2024-01-15").exists()


def test_log_appends_on_repeated_runs(reconciler_live: PriceReconciler) -> None:
    """Running twice with same run_date and same data_date appends to the same file."""
    live = pd.DataFrame([_live_row(market="Pune", crop="onion", price_modal=1000.0)])
    hist = pd.DataFrame([_hist_row(market="Pune", crop="onion", price_modal=1100.0)])
    run_date = date_type(2024, 1, 15)
    reconciler_live.reconcile(live, hist, run_date=run_date)
    reconciler_live.reconcile(live, hist, run_date=run_date)
    lines = _log_path(reconciler_live, "2024-01-15").read_text().strip().split("\n")
    assert len(lines) == 2


def test_multi_data_date_rows_split_into_separate_files(reconciler_live: PriceReconciler) -> None:
    """
    Rows with different arrival dates in a single reconcile() call must land in
    separate data_date files under the same run_date partition.
    This is the partition-key discipline: run_date=outer, data_date=inner.
    """
    date_jan15 = pd.Timestamp("2024-01-15")
    date_jan16 = pd.Timestamp("2024-01-16")
    live = pd.DataFrame([
        _live_row(date=date_jan15, price_modal=1000.0),
        _live_row(date=date_jan16, price_modal=1100.0),
    ])
    hist = pd.DataFrame([
        _hist_row(date=date_jan15, price_modal=1050.0),
        _hist_row(date=date_jan16, price_modal=1080.0),
    ])
    run_date = date_type(2024, 1, 20)
    reconciler_live.reconcile(live, hist, run_date=run_date)

    file_jan15 = _log_path(reconciler_live, "2024-01-20", "2024-01-15")
    file_jan16 = _log_path(reconciler_live, "2024-01-20", "2024-01-16")
    assert file_jan15.exists(), "Missing data_date=2024-01-15.jsonl under run_date=2024-01-20"
    assert file_jan16.exists(), "Missing data_date=2024-01-16.jsonl under run_date=2024-01-20"
    assert len(file_jan15.read_text().strip().split("\n")) == 1
    assert len(file_jan16.read_text().strip().split("\n")) == 1


# ---------------------------------------------------------------------------
# District key correctness
# ---------------------------------------------------------------------------

def test_same_market_name_different_district_stays_separate(reconciler: PriceReconciler) -> None:
    """
    'Shivaji Market' exists as distinct APMC yards in multiple MH districts.
    Without district_canonical in the natural key, these rows would collapse
    into one, corrupting prices from unrelated markets. They must remain
    separate rows in the reconciled output.
    """
    live = pd.DataFrame([
        _live_row(market="Shivaji Market", crop="onion", district="Pune",       price_modal=1000.0),
        _live_row(market="Shivaji Market", crop="onion", district="Kolhapur",   price_modal=1200.0),
        _live_row(market="Shivaji Market", crop="onion", district="Ahmednagar", price_modal=950.0),
    ])
    hist = pd.DataFrame([
        _hist_row(market="Shivaji Market", crop="onion", district="Pune",       price_modal=1050.0),
        _hist_row(market="Shivaji Market", crop="onion", district="Kolhapur",   price_modal=1180.0),
        _hist_row(market="Shivaji Market", crop="onion", district="Ahmednagar", price_modal=960.0),
    ])
    result = reconciler.reconcile(live, hist)

    assert len(result) == 3, (
        f"Expected 3 rows (one per district), got {len(result)}. "
        "district_canonical missing from natural key causes cross-district collapse."
    )
    # History price wins per district
    pune_price = float(result[result["district_canonical"] == "Pune"]["price_modal"].iloc[0])
    kolhapur_price = float(result[result["district_canonical"] == "Kolhapur"]["price_modal"].iloc[0])
    ahmednagar_price = float(result[result["district_canonical"] == "Ahmednagar"]["price_modal"].iloc[0])
    assert pune_price == 1050.0
    assert kolhapur_price == 1180.0
    assert ahmednagar_price == 960.0


# ---------------------------------------------------------------------------
# Enhanced winner policy — three-way decision
# ---------------------------------------------------------------------------

def test_bulk_invalid_zero_live_wins(reconciler: PriceReconciler) -> None:
    """bulk price_modal=0 → agmarknet row wins; reconciled output contains live price."""
    live = pd.DataFrame([_live_row(price_modal=4200.0)])
    hist = pd.DataFrame([_hist_row(price_modal=0.0)])
    result = reconciler.reconcile(live, hist)
    assert len(result) == 1
    assert float(result["price_modal"].iloc[0]) == 4200.0


def test_bulk_invalid_null_live_wins(reconciler: PriceReconciler) -> None:
    """bulk price_modal=None → agmarknet row wins."""
    live = pd.DataFrame([_live_row(price_modal=3500.0)])
    hist = pd.DataFrame([_hist_row(price_modal=None)])
    result = reconciler.reconcile(live, hist)
    assert len(result) == 1
    assert float(result["price_modal"].iloc[0]) == 3500.0


def test_both_invalid_quarantine_not_in_output(reconciler: PriceReconciler) -> None:
    """Both sources have price_modal=0/null → row excluded from reconciled output."""
    live = pd.DataFrame([_live_row(price_modal=0.0)])
    hist = pd.DataFrame([_hist_row(price_modal=None)])
    result = reconciler.reconcile(live, hist)
    assert result.empty


def test_bulk_zero_live_valid_log_reason(reconciler_live: PriceReconciler) -> None:
    """bulk_invalid_fallback_live reason written to log when bulk has zero price."""
    live = pd.DataFrame([_live_row(price_modal=4200.0)])
    hist = pd.DataFrame([_hist_row(price_modal=0.0)])
    reconciler_live.reconcile(live, hist, run_date=date_type(2024, 1, 15))
    lp = _log_path(reconciler_live, "2024-01-15")
    assert lp.exists()
    entry = json.loads(lp.read_text().strip())
    assert entry["decision"] == "bulk_invalid_fallback_live"
    assert entry["reason"] == "bulk_invalid_fallback_live"
    assert entry["price_modal_live"] == pytest.approx(4200.0)


def test_both_invalid_quarantine_written(reconciler_live: PriceReconciler) -> None:
    """Quarantine parquet is written when both sources have invalid price."""
    live = pd.DataFrame([_live_row(price_modal=0.0)])
    hist = pd.DataFrame([_hist_row(price_modal=None)])
    reconciler_live.reconcile(live, hist, run_date=date_type(2024, 1, 15))
    q_path = reconciler_live.quarantine_root / "run_date=2024-01-15.parquet"
    assert q_path.exists()
    q_df = pd.read_parquet(q_path)
    assert len(q_df) == 1
    assert "_quarantine_reasons" in q_df.columns
    assert "_quarantine_stage" in q_df.columns
    assert q_df["_quarantine_stage"].iloc[0] == "reconcile"


def test_both_invalid_no_quarantine_in_dry_run(reconciler: PriceReconciler) -> None:
    """dry_run=True suppresses quarantine file write."""
    live = pd.DataFrame([_live_row(price_modal=0.0)])
    hist = pd.DataFrame([_hist_row(price_modal=None)])
    reconciler.reconcile(live, hist, run_date=date_type(2024, 1, 15))
    assert not reconciler.quarantine_root.exists()


def test_mixed_overlap_all_three_decisions(reconciler: PriceReconciler) -> None:
    """Three overlapping rows hit three different decision paths."""
    date = pd.Timestamp("2024-01-15")
    live = pd.DataFrame([
        _live_row(market="Pune",   crop="onion",   price_modal=1000.0, date=date),
        _live_row(market="Latur",  crop="soybean", price_modal=4200.0, date=date),
        _live_row(market="Nagpur", crop="tomato",  price_modal=0.0,    date=date),
    ])
    hist = pd.DataFrame([
        _hist_row(market="Pune",   crop="onion",   price_modal=1050.0, date=date),  # bulk wins
        _hist_row(market="Latur",  crop="soybean", price_modal=0.0,    date=date),  # live wins
        _hist_row(market="Nagpur", crop="tomato",  price_modal=None,   date=date),  # quarantine
    ])
    result = reconciler.reconcile(live, hist)
    assert len(result) == 2
    pune = result[result["market_name"] == "Pune"]
    latur = result[result["market_name"] == "Latur"]
    assert float(pune["price_modal"].iloc[0]) == 1050.0
    assert float(latur["price_modal"].iloc[0]) == 4200.0
    assert result[result["market_name"] == "Nagpur"].empty


# ---------------------------------------------------------------------------
# Grade normalization unit tests
# ---------------------------------------------------------------------------

def test_normalize_grade_none_returns_unspecified() -> None:
    assert normalize_grade(None) == "unspecified"


def test_normalize_grade_empty_string_returns_unspecified() -> None:
    assert normalize_grade("") == "unspecified"
    assert normalize_grade("   ") == "unspecified"


def test_normalize_grade_case_insensitive() -> None:
    assert normalize_grade("faq") == "FAQ"
    assert normalize_grade("FAQ") == "FAQ"
    assert normalize_grade("Faq") == "FAQ"
    assert normalize_grade("LOCAL") == "Local"
    assert normalize_grade("non-FAQ") == "Non-FAQ"


def test_normalize_grade_whitespace_stripped() -> None:
    assert normalize_grade("  FAQ  ") == "FAQ"
    assert normalize_grade("\tLocal\n") == "Local"


def test_normalize_grade_aliases() -> None:
    assert normalize_grade("Fair Average Quality") == "FAQ"
    assert normalize_grade("fair average") == "FAQ"
    assert normalize_grade("Non FAQ") == "Non-FAQ"
    assert normalize_grade("nonfaq") == "Non-FAQ"
    assert normalize_grade("local variety") == "Local"


def test_normalize_grade_unmappable_returns_unknown() -> None:
    assert normalize_grade("XYZ123") == "unknown"
    assert normalize_grade("???") == "unknown"


def test_normalize_grade_never_returns_none() -> None:
    for val in [None, "", "FAQ", "garbage", "  ", "Local"]:
        result = normalize_grade(val)
        assert result is not None
        assert isinstance(result, str)


# ---------------------------------------------------------------------------
# Grade in natural key — reconciler behaviour
# ---------------------------------------------------------------------------

def test_same_grade_reconciles_bulk_wins(reconciler: PriceReconciler) -> None:
    """Same grade on both sides → single overlap row; bulk wins."""
    live = pd.DataFrame([_live_row(price_modal=1000.0, grade="FAQ")])
    hist = pd.DataFrame([_hist_row(price_modal=1100.0, grade_raw="FAQ")])
    result = reconciler.reconcile(live, hist)
    assert len(result) == 1
    assert float(result["price_modal"].iloc[0]) == 1100.0


def test_different_grades_stay_separate(reconciler: PriceReconciler) -> None:
    """
    Same market/crop/variety/date but different grades → two distinct rows.
    Local and FAQ are different grades; collapsing them would corrupt prices.
    """
    live = pd.DataFrame([_live_row(price_modal=950.0,  grade="Local")])
    hist = pd.DataFrame([_hist_row(price_modal=1050.0, grade_raw="FAQ")])
    result = reconciler.reconcile(live, hist)
    assert len(result) == 2, (
        "Local and FAQ are distinct grades — they must not collapse "
        "onto a single row even when all other key fields match."
    )
    prices = sorted(result["price_modal"].astype(float).tolist())
    assert prices == [950.0, 1050.0]


def test_same_market_three_grades_all_preserved(reconciler: PriceReconciler) -> None:
    """Three grades at same market on same day → three rows."""
    date = pd.Timestamp("2024-01-15")
    live = pd.DataFrame([
        _live_row(price_modal=950.0,  grade="Local",   date=date),
        _live_row(price_modal=1000.0, grade="FAQ",     date=date),
        _live_row(price_modal=1200.0, grade="Non-FAQ", date=date),
    ])
    hist = pd.DataFrame(columns=list(_hist_row().keys()))
    result = reconciler.reconcile(live, hist)
    assert len(result) == 3


def test_grade_alias_reconciles_correctly(reconciler: PriceReconciler) -> None:
    """'Fair Average Quality' alias normalises to FAQ and matches bulk 'FAQ' row."""
    live = pd.DataFrame([_live_row(price_modal=1000.0, grade="Fair Average Quality")])
    hist = pd.DataFrame([_hist_row(price_modal=1100.0, grade_raw="FAQ")])
    result = reconciler.reconcile(live, hist)
    assert len(result) == 1
    assert float(result["price_modal"].iloc[0]) == 1100.0


def test_grade_canonical_column_present_in_output(reconciler: PriceReconciler) -> None:
    """Reconciled output retains grade_canonical column."""
    live = pd.DataFrame([_live_row(grade="Local")])
    hist = pd.DataFrame([_hist_row(grade_raw="FAQ")])
    result = reconciler.reconcile(live, hist)
    assert "grade_canonical" in result.columns

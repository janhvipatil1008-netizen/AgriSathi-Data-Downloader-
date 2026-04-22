"""
End-to-end data layer verification — read-only, no writes.

Runs five DuckDB queries against the current state of the data lake and
reports results with warnings. Designed to be run before RAG work begins
to confirm the data layer is sound.

Usage:
    uv run python scripts/verify_data_layer.py
"""
from __future__ import annotations

import json
import sys
import textwrap
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd

from src.normalize.grade import normalize_grade

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"

VIDARBHA = [
    "Yavatmal", "Wardha", "Nagpur", "Amravati", "Akola",
    "Buldhana", "Washim", "Chandrapur", "Gadchiroli", "Gondia", "Bhandara",
]

TODAY = date.today()
CUTOFF_14 = (TODAY - timedelta(days=14)).isoformat()
CUTOFF_30 = (TODAY - timedelta(days=30)).isoformat()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _header(n: int, title: str) -> None:
    print(f"\n{'='*70}")
    print(f"  Query {n}: {title}")
    print(f"{'='*70}")


def _sql_block(sql: str) -> None:
    print("\n[SQL]")
    for line in textwrap.dedent(sql).strip().splitlines():
        print("  " + line)


def _warn(msg: str) -> None:
    print(f"\n  [WARN] {msg}")


def _info(msg: str) -> None:
    print(f"  [info] {msg}")


def _print_table(df: pd.DataFrame, limit: int = 20) -> None:
    if df.empty:
        print("\n  (no rows)")
        return
    print(f"\n  Rows: {len(df)}")
    display = df.head(limit).to_string(index=False)
    for line in display.splitlines():
        print("  " + line)
    if len(df) > limit:
        print(f"  ... ({len(df) - limit} more rows not shown)")


def _null_rate(df: pd.DataFrame, col: str) -> str:
    if col not in df.columns or df.empty:
        return "N/A"
    rate = df[col].isna().mean() * 100
    return f"{rate:.1f}%"


# ---------------------------------------------------------------------------
# Reconciled output
# ---------------------------------------------------------------------------

def _load_reconciled() -> pd.DataFrame:
    """
    Load reconciled mandi price data.

    The reconciler (PriceReconciler) currently has no persistence layer —
    reconcile() returns a DataFrame but does not write it to disk. Until a
    reconcile → Parquet writer is added, we load all available agmarknet
    clean Parquet and treat it as the reconciled output (no data_gov_history
    runs exist yet, so there is no overlap to resolve).
    """
    clean_agmarknet = DATA / "clean" / "agmarknet"
    parquet_files = list(clean_agmarknet.glob("**/*.parquet"))
    if not parquet_files:
        return pd.DataFrame()
    return pd.concat([pd.read_parquet(f) for f in parquet_files], ignore_index=True)


def _load_weather() -> pd.DataFrame:
    clean_weather = DATA / "clean" / "imd_weather"
    parquet_files = list(clean_weather.glob("**/*.parquet")) if clean_weather.exists() else []
    if not parquet_files:
        return pd.DataFrame()
    return pd.concat([pd.read_parquet(f) for f in parquet_files], ignore_index=True)


def _load_reconcile_logs() -> pd.DataFrame:
    """Load all reconcile JSONL log entries into a single DataFrame."""
    log_root = DATA / "reconcile" / "logs"
    if not log_root.exists():
        return pd.DataFrame()
    rows = []
    for jsonl_file in log_root.glob("**/*.jsonl"):
        # Extract run_date and data_date from the Hive-style path
        run_date = jsonl_file.parent.name.replace("run_date=", "")
        data_date = jsonl_file.stem.replace("data_date=", "")
        for line in jsonl_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                entry = json.loads(line)
                entry.setdefault("run_date", run_date)
                entry.setdefault("data_date", data_date)
                rows.append(entry)
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"])
    return df


# ---------------------------------------------------------------------------
# Query 1 — Soybean prices in Latur, last 14 days
# ---------------------------------------------------------------------------

def query1_soybean_latur(con: duckdb.DuckDBPyConnection, prices: pd.DataFrame) -> None:
    _header(1, "Soybean modal prices at markets in Latur district, last 14 days")

    if prices.empty:
        _warn("No reconciled price data found. Run agmarknet connector first.")
        _info("Expected path: data/clean/agmarknet/date=YYYY-MM-DD/data.parquet")
        return

    # Register as DuckDB relation
    con.register("prices", prices)

    sql = f"""
        SELECT
            date,
            district_canonical,
            market_name,
            crop_canonical,
            variety,
            price_modal,
            price_min,
            price_max,
            unit_canonical,
            'agmarknet' AS source_winner
        FROM prices
        WHERE district_canonical = 'Latur'
          AND crop_canonical     = 'soybean'
          AND date >= '{CUTOFF_14}'
        ORDER BY date DESC, market_name
    """
    _sql_block(sql)

    result = con.execute(sql).df()
    _print_table(result)

    # Warnings
    date_range = (
        f"{result['date'].min().date()} to {result['date'].max().date()}"
        if not result.empty else "none"
    )
    _info(f"Date range in result: {date_range}")
    _info(f"price_modal null rate: {_null_rate(result, 'price_modal')}")

    if result.empty:
        _warn(
            "Zero rows for Latur / soybean. Either the connector hasn't run for "
            "this period, or soybean wasn't traded. Check data/clean/agmarknet/ "
            "partition dates."
        )

    # Check all prices are available in full dataset
    all_latur = con.execute(
        "SELECT COUNT(*) FROM prices WHERE district_canonical = 'Latur'"
    ).fetchone()[0]
    _info(f"Total Latur rows across all crops: {all_latur}")

    if all_latur == 0:
        _warn("No Latur rows at all — district normalisation may have failed for Latur.")

    # Note about source_winner column
    _info(
        "source_winner='agmarknet' for all rows: PriceReconciler has no persistence layer "
        "yet. Once reconciler writes clean_reconciled/, this column will reflect actual "
        "winner decisions (bulk_winner / bulk_invalid_fallback_live)."
    )


# ---------------------------------------------------------------------------
# Query 2 — Rainfall summary for Pune, last 30 days
# ---------------------------------------------------------------------------

def query2_pune_rainfall(con: duckdb.DuckDBPyConnection, weather: pd.DataFrame) -> None:
    _header(2, "Rainfall total for Pune district, last 30 days")

    if weather.empty:
        _warn("No imd_weather clean data found. IMDWeatherConnector has not been run yet.")
        _info("Expected path: data/clean/imd_weather/date=YYYY-MM-DD/data.parquet")
        _info("Run: uv run python -m src.pipeline.run --source imd_weather")
        return

    con.register("weather", weather)

    # Schema probe
    cols = set(weather.columns)
    date_col   = "date"            if "date"            in cols else None
    dist_col   = "district_raw"    if "district_raw"    in cols else "district_canonical"
    rain_col   = "rainfall_mm"     if "rainfall_mm"     in cols else None
    tmax_col   = "temp_max_c"      if "temp_max_c"      in cols else None

    if not rain_col:
        _warn(f"Expected 'rainfall_mm' column not found. Columns: {sorted(cols)}")
        return

    sql = f"""
        SELECT
            SUM("{rain_col}")                                         AS total_rainfall_mm,
            COUNT(*)                                                  AS days_total,
            COUNT(*) FILTER (WHERE "{rain_col}" > 0)                 AS days_with_rain,
            MAX("{rain_col}")                                         AS max_daily_mm,
            MIN("{date_col}")                                         AS date_from,
            MAX("{date_col}")                                         AS date_to
        FROM weather
        WHERE {dist_col} = 'Pune'
          AND "{date_col}" >= '{CUTOFF_30}'
    """
    _sql_block(sql)

    result = con.execute(sql).df()
    _print_table(result)

    total = result["total_rainfall_mm"].iloc[0] if not result.empty else None
    days  = result["days_total"].iloc[0]         if not result.empty else 0

    if days == 0:
        _warn("No Pune weather rows in last 30 days.")
    elif total is not None and total == 0:
        _warn("Total rainfall is 0.0 — may be correct (dry season) or a fill issue.")

    _info(f"rainfall_mm null rate: {_null_rate(weather[weather[dist_col] == 'Pune'] if dist_col in weather.columns else weather, rain_col)}")


# ---------------------------------------------------------------------------
# Query 3 — Cotton prices across Vidarbha, most recent date per district
# ---------------------------------------------------------------------------

def query3_vidarbha_cotton(con: duckdb.DuckDBPyConnection, prices: pd.DataFrame) -> None:
    _header(3, "Cotton prices across Vidarbha districts — most recent arrival date per district")

    if prices.empty:
        _warn("No reconciled price data found.")
        return

    con.register("prices_v", prices)

    vidarbha_sql = ", ".join(f"'{d}'" for d in VIDARBHA)

    sql = f"""
        WITH latest AS (
            SELECT
                district_canonical,
                MAX(date) AS latest_date
            FROM prices_v
            WHERE district_canonical IN ({vidarbha_sql})
              AND crop_canonical = 'cotton'
            GROUP BY district_canonical
        )
        SELECT
            p.district_canonical,
            p.date         AS arrival_date,
            p.market_name,
            p.variety,
            p.price_modal,
            p.price_min,
            p.price_max,
            p.unit_canonical
        FROM prices_v p
        JOIN latest l
          ON p.district_canonical = l.district_canonical
         AND p.date = l.latest_date
         AND p.crop_canonical = 'cotton'
        ORDER BY p.district_canonical
    """
    _sql_block(sql)

    result = con.execute(sql).df()
    _print_table(result)

    found_districts = set(result["district_canonical"].unique()) if not result.empty else set()
    missing = sorted(set(VIDARBHA) - found_districts)

    _info(f"Vidarbha districts with cotton data:  {len(found_districts)}/11")
    if missing:
        _warn(f"No cotton rows for: {', '.join(missing)}")
        _info(
            "Missing districts may not have traded cotton on any fetched date, "
            "or the connector has only been run for a single day."
        )

    _info(f"price_modal null rate: {_null_rate(result, 'price_modal')}")


# ---------------------------------------------------------------------------
# Query 4 — Grade A cotton prices across Vidarbha
# ---------------------------------------------------------------------------

def query4_grade_a_cotton_vidarbha(con: duckdb.DuckDBPyConnection, prices: pd.DataFrame) -> None:
    _header(4, "Latest Grade A cotton prices across Vidarbha districts")

    if prices.empty:
        _warn("No reconciled price data found.")
        return

    # Derive grade_canonical if not already present (reconciler adds it; raw
    # agmarknet parquet has 'grade' instead)
    if "grade_canonical" not in prices.columns:
        source_col = "grade" if "grade" in prices.columns else "grade_raw" if "grade_raw" in prices.columns else None
        if source_col:
            prices = prices.copy()
            prices["grade_canonical"] = prices[source_col].map(normalize_grade)
        else:
            _warn("No grade column found in price data (expected 'grade' or 'grade_raw').")
            return

    # Report the full grade distribution first so a zero-row result is explained
    dist = prices["grade_canonical"].value_counts()
    _info("grade_canonical distribution in reconciled prices:")
    for grade, count in dist.items():
        pct = count / len(prices) * 100
        print(f"    {grade:<15} {count:>5}  ({pct:.1f}%)")

    con.register("prices_g", prices)
    vidarbha_sql = ", ".join(f"'{d}'" for d in VIDARBHA)

    sql = f"""
        WITH latest AS (
            SELECT district_canonical, MAX(date) AS latest_date
            FROM prices_g
            WHERE district_canonical IN ({vidarbha_sql})
              AND crop_canonical    = 'cotton'
              AND grade_canonical   = 'Grade A'
            GROUP BY district_canonical
        )
        SELECT
            p.district_canonical,
            p.market_name,
            p.grade_canonical,
            p.price_modal,
            p.price_min,
            p.price_max,
            p.date AS arrival_date
        FROM prices_g p
        JOIN latest l
          ON p.district_canonical = l.district_canonical
         AND p.date = l.latest_date
         AND p.crop_canonical  = 'cotton'
         AND p.grade_canonical = 'Grade A'
        ORDER BY p.district_canonical
    """
    _sql_block(sql)

    result = con.execute(sql).df()
    _print_table(result)

    if result.empty:
        _warn(
            "Zero rows for grade_canonical='Grade A'. "
            "See grade distribution above — 'Grade A' is a forward-declared canonical "
            "value in GRADE_CANONICAL but does not appear in current production data. "
            "Agmarknet currently emits only: FAQ, Local, Non-FAQ. "
            "'Grade A' will appear once detailed grading data arrives post-2024."
        )
        # Show what cotton grades DO exist in Vidarbha
        vidarbha_cotton = prices[
            prices["district_canonical"].isin(VIDARBHA) &
            (prices["crop_canonical"] == "cotton")
        ]
        if not vidarbha_cotton.empty:
            cotton_grades = vidarbha_cotton["grade_canonical"].value_counts()
            _info("Cotton grade distribution in Vidarbha (actual data):")
            for g, c in cotton_grades.items():
                print(f"    {g:<15} {c:>5}")


# ---------------------------------------------------------------------------
# Query 5 — Reconciliation audit: bulk_invalid_fallback_live rows
# ---------------------------------------------------------------------------

def query5_reconcile_audit(con: duckdb.DuckDBPyConnection, logs: pd.DataFrame) -> None:
    _header(5, "Reconcile audit — bulk_invalid_fallback_live rows, last 30 days")

    if logs.empty:
        _warn(
            "No reconcile log files found at data/reconcile/logs/. "
            "PriceReconciler has not been run with dry_run=False yet, "
            "or no overlapping rows existed in any run to date."
        )
        _info("Expected path: data/reconcile/logs/run_date=YYYY-MM-DD/data_date=YYYY-MM-DD.jsonl")
        _info(
            "Reconcile logs are written only when both agmarknet AND data_gov_history "
            "have clean data for overlapping dates. data_gov_history has not been run yet."
        )
        return

    con.register("recon_logs", logs)

    sql = f"""
        SELECT
            date,
            run_date,
            district_canonical,
            market_name,
            crop_canonical,
            variety,
            decision,
            price_modal_live,
            price_modal_hist,
            pct_diff,
            flag_review
        FROM recon_logs
        WHERE decision = 'bulk_invalid_fallback_live'
          AND date >= '{CUTOFF_30}'
        ORDER BY date DESC, district_canonical, market_name
    """
    _sql_block(sql)

    result = con.execute(sql).df()
    _print_table(result)

    if result.empty:
        _info("No bulk_invalid_fallback_live decisions in last 30 days.")
    else:
        flagged = result[result.get("flag_review", pd.Series(False))]
        _info(f"Rows needing review (flag_review=True): {len(flagged)}")
        null_hist = result["price_modal_hist"].isna().sum() if "price_modal_hist" in result.columns else "N/A"
        _info(f"Rows with null bulk price: {null_hist}")

    # Also show overall decision distribution across all log entries
    total = len(logs)
    if total > 0:
        _info(f"Overall reconcile log entry count: {total}")
        decision_dist = logs["decision"].value_counts() if "decision" in logs.columns else pd.Series()
        for decision, count in decision_dist.items():
            print(f"    {decision:<35} {count:>5}  ({count/total*100:.1f}%)")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    print("\nAgrisathi Data Layer Verification")
    print(f"Run date : {TODAY}")
    print(f"Data root: {DATA}")

    # Data layer inventory
    print("\n[Data layer inventory]")
    for source in ("agmarknet", "imd_weather", "data_gov_history"):
        path = DATA / "clean" / source
        files = list(path.glob("**/*.parquet")) if path.exists() else []
        status = f"{len(files)} parquet file(s)" if files else "NO DATA"
        print(f"  {source:<22} {status}")

    recon_path = DATA / "reconcile" / "logs"
    log_count = len(list(recon_path.glob("**/*.jsonl"))) if recon_path.exists() else 0
    print(f"  {'reconcile logs':<22} {log_count} jsonl file(s)")

    prices = _load_reconciled()
    weather = _load_weather()
    recon_logs = _load_reconcile_logs()

    con = duckdb.connect()

    query1_soybean_latur(con, prices)
    query2_pune_rainfall(con, weather)
    query3_vidarbha_cotton(con, prices)
    query4_grade_a_cotton_vidarbha(con, prices)
    query5_reconcile_audit(con, recon_logs)

    print(f"\n{'='*70}")
    print("  Verification complete.")
    print(f"{'='*70}\n")


if __name__ == "__main__":
    main()

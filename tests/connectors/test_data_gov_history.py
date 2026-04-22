"""
Tests for DataGovHistoryConnector.

Uses a real recorded fixture (tests/fixtures/data_gov_history/sample_march_2024.json)
which contains 5 Maharashtra records for Arrival_Date=15/03/2024, total=1239.

All HTTP calls are mocked via respx — no network calls are made.
"""
from __future__ import annotations

import json
from datetime import date as date_type
from pathlib import Path

import pandas as pd
import pytest
import respx
from httpx import Response

from src.config import PipelineConfig
from src.connectors.data_gov_history import DataGovHistoryConnector, _BASE_URL

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_FIXTURE_PATH = Path(__file__).parent.parent / "fixtures" / "data_gov_history" / "sample_march_2024.json"


def _load_fixture() -> bytes:
    return _FIXTURE_PATH.read_bytes()


def _json_response(data: dict) -> Response:
    return Response(200, json=data, headers={"content-type": "application/json"})


def make_page(base_fixture_bytes: bytes, total: int, count: int) -> dict:
    """Clone fixture records (repeating as needed), overwrite envelope total/count."""
    body = json.loads(base_fixture_bytes)
    base = body.get("records", [])
    records = (base * (count // len(base) + 1))[:count]
    return {**body, "total": total, "count": count, "records": records}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def fixture_bytes() -> bytes:
    return _load_fixture()


@pytest.fixture()
def connector(tmp_path: Path) -> DataGovHistoryConnector:
    cfg = PipelineConfig(
        data_root=tmp_path / "data",
        manifests_root=tmp_path / "manifests",
        dry_run=True,
        log_level="WARNING",
    )
    # Single-day range: 15/03/2024 only — matches the fixture
    return DataGovHistoryConnector(
        config=cfg,
        start_date=date_type(2024, 3, 15),
        end_date=date_type(2024, 3, 15),
    )


# ---------------------------------------------------------------------------
# parse() correctness
# ---------------------------------------------------------------------------

@respx.mock
def test_parse_returns_expected_columns(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])

    assert "district_raw" in df.columns
    assert "commodity_raw" in df.columns
    assert "price_modal" in df.columns
    assert "unit_raw" in df.columns
    assert "grade_raw" in df.columns
    assert "commodity_code" in df.columns
    assert "_fetch_url" in df.columns
    assert "_fetched_at" in df.columns


@respx.mock
def test_parse_row_count_matches_fixture(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """Fixture has 5 records."""
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    assert len(df) == 5


@respx.mock
def test_parse_prices_are_float(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """Price fields from fixture are strings — must be coerced to float64."""
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    assert df["price_modal"].dtype == "float64"
    assert df["price_min"].dtype == "float64"
    assert df["price_max"].dtype == "float64"
    assert (df["price_modal"] > 0).all()


@respx.mock
def test_parse_date_is_datetime(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """Arrival_Date DD/MM/YYYY must be parsed as datetime."""
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    assert pd.api.types.is_datetime64_any_dtype(df["date"])
    # All rows should parse to 2024-03-15
    assert (df["date"].dt.date == date_type(2024, 3, 15)).all()


@respx.mock
def test_parse_unit_raw_is_quintal(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    assert (df["unit_raw"] == "quintal").all()


@respx.mock
def test_parse_grade_raw_faq_preserved(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """'FAQ' is a valid grade value and must not be treated as null."""
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    assert "grade_raw" in df.columns
    assert (df["grade_raw"] == "FAQ").all()


@respx.mock
def test_parse_commodity_code_is_str(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """Commodity_Code is int in the March 2024 fixture — must be coerced to str."""
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    # Accept both legacy object dtype and newer pandas StringDtype
    assert pd.api.types.is_string_dtype(df["commodity_code"]) or df["commodity_code"].dtype == object
    assert (df["commodity_code"] == "78").all()


@respx.mock
def test_parse_empty_records_returns_empty_df(connector: DataGovHistoryConnector):
    empty = json.dumps({"total": 0, "count": 0, "records": []}).encode()
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=empty, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    assert df.empty


@respx.mock
def test_parse_price_modal_specific_values(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """Spot-check specific modal prices from the fixture."""
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    modal_prices = set(df["price_modal"].tolist())
    # Fixture records: 1500, 1076, 1400, 525, 1000
    assert 1500.0 in modal_prices
    assert 1076.0 in modal_prices
    assert 525.0 in modal_prices


# ---------------------------------------------------------------------------
# fetch_raw() / pagination
# ---------------------------------------------------------------------------

@respx.mock
def test_fetch_raw_single_page_less_than_limit(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """Fixture has 5 records with total=1239 but count=5 (< PAGE_SIZE=100) -> stop after 1 page."""
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    results = connector.fetch_raw()
    # Single date range -> 1 page (count=5 < 100)
    assert len(results) == 1


@respx.mock
def test_fetch_raw_returns_fetch_result_objects(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    from src.connectors.base import FetchResult
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    results = connector.fetch_raw()
    assert all(isinstance(r, FetchResult) for r in results)


@respx.mock
def test_pagination_fetches_all_pages(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """When a page is full (100 records), fetch the next page."""
    page1 = make_page(fixture_bytes, total=105, count=100)
    page2 = make_page(fixture_bytes, total=105, count=5)

    route = respx.get(url__startswith=_BASE_URL).mock(side_effect=[
        _json_response(page1),
        _json_response(page2),
    ])

    results = connector.fetch_raw()
    assert len(results) == 2
    assert route.call_count == 2
    second_params = dict(route.calls[1].request.url.params)
    assert second_params["offset"] == "100"


@respx.mock
def test_partial_last_page_terminates_loop(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """Partial last page (count < PAGE_SIZE) terminates pagination."""
    page1 = make_page(fixture_bytes, total=999, count=100)
    page2 = make_page(fixture_bytes, total=999, count=3)

    route = respx.get(url__startswith=_BASE_URL).mock(side_effect=[
        _json_response(page1),
        _json_response(page2),
    ])

    results = connector.fetch_raw()
    assert len(results) == 2
    assert route.call_count == 2  # no spurious 3rd request


@respx.mock
def test_empty_date_returns_one_fetch_result_and_empty_df(connector: DataGovHistoryConnector):
    """A date with no records (holiday/closure) must still produce one FetchResult."""
    empty = {"total": 0, "count": 0, "records": []}
    respx.get(url__startswith=_BASE_URL).mock(return_value=_json_response(empty))

    results = connector.fetch_raw()
    assert len(results) == 1  # still record the HTTP request in the manifest

    df = connector.parse(results[0])
    assert df.empty


@respx.mock
def test_multi_day_range_fetches_one_request_per_day(tmp_path: Path, fixture_bytes: bytes):
    """A 3-day range with each date returning a single partial page = 3 requests total."""
    cfg = PipelineConfig(
        data_root=tmp_path / "data",
        manifests_root=tmp_path / "manifests",
        dry_run=True,
        log_level="WARNING",
    )
    connector = DataGovHistoryConnector(
        config=cfg,
        start_date=date_type(2024, 3, 15),
        end_date=date_type(2024, 3, 17),
    )

    # Each day returns 5 records (< PAGE_SIZE) -> 1 request per day, 3 total
    route = respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )

    results = connector.fetch_raw()
    assert len(results) == 3
    assert route.call_count == 3


@respx.mock
def test_date_filter_param_format(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """Arrival_Date filter must use DD/MM/YYYY format and PascalCase key."""
    route = respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    connector.fetch_raw()
    params = dict(route.calls[0].request.url.params)
    assert params.get("filters[Arrival_Date]") == "15/03/2024"


@respx.mock
def test_state_filter_is_maharashtra(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    route = respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    connector.fetch_raw()
    params = dict(route.calls[0].request.url.params)
    assert params.get("filters[State]") == "Maharashtra"


@respx.mock
def test_api_key_not_in_manifest_params(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """API key must be stripped from FetchResult.params to avoid logging credentials."""
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    results = connector.fetch_raw()
    assert "api-key" not in results[0].params


@respx.mock
def test_source_name(connector: DataGovHistoryConnector):
    assert connector.source_name() == "data_gov_history"


@respx.mock
def test_tier_is_3(connector: DataGovHistoryConnector):
    assert connector.TIER == 3


@respx.mock
def test_dedup_key_contains_required_fields(connector: DataGovHistoryConnector):
    assert "date" in connector.DEDUP_KEY
    assert "district_canonical" in connector.DEDUP_KEY
    assert "market_name" in connector.DEDUP_KEY
    assert "crop_canonical" in connector.DEDUP_KEY


# ---------------------------------------------------------------------------
# District / commodity values round-trip from fixture
# ---------------------------------------------------------------------------

@respx.mock
def test_parse_district_raw_values(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """Fixture has records for Nagpur, Nandurbar, Pune (x2), Satara."""
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    districts = set(df["district_raw"].tolist())
    assert "Nagpur" in districts
    assert "Pune" in districts
    assert "Satara" in districts


@respx.mock
def test_parse_commodity_raw_all_tomato(connector: DataGovHistoryConnector, fixture_bytes: bytes):
    """All 5 fixture records are Tomato."""
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    assert (df["commodity_raw"] == "Tomato").all()

from __future__ import annotations

import json
from datetime import date as date_type
from pathlib import Path

import pandas as pd
import pytest
import respx
from httpx import Response

from src.config import PipelineConfig
from src.connectors.agmarknet import AgMarkNetConnector, _BASE_URL

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_page(base_fixture_bytes: bytes, total: int, count: int) -> dict:
    """Clone fixture records (repeating as needed), overwrite envelope total/count."""
    body = json.loads(base_fixture_bytes)
    base = body.get("records", [])
    # Repeat base records to reach the requested count (simulates a full page)
    records = (base * (count // len(base) + 1))[:count]
    return {**body, "total": total, "count": count, "records": records}


def _json_response(data: dict) -> Response:
    return Response(200, json=data, headers={"content-type": "application/json"})


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def agmarknet_fixture() -> bytes:
    return (Path(__file__).parent.parent / "fixtures" / "agmarknet_sample.json").read_bytes()


@pytest.fixture()
def connector(tmp_path: Path) -> AgMarkNetConnector:
    cfg = PipelineConfig(
        data_root=tmp_path / "data",
        manifests_root=tmp_path / "manifests",
        dry_run=True,
        log_level="WARNING",
    )
    return AgMarkNetConnector(config=cfg, target_date=date_type(2026, 4, 18))


# ---------------------------------------------------------------------------
# parse() correctness
# ---------------------------------------------------------------------------

@respx.mock
def test_parse_returns_expected_columns(connector: AgMarkNetConnector, agmarknet_fixture: bytes):
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=agmarknet_fixture, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])

    assert "district_raw" in df.columns
    assert "commodity_raw" in df.columns
    assert "price_modal" in df.columns
    assert "unit_raw" in df.columns
    assert "_fetch_url" in df.columns
    assert "_fetched_at" in df.columns
    assert len(df) == 10  # agmarknet_sample.json has 10 records


@respx.mock
def test_parse_prices_are_float(connector: AgMarkNetConnector, agmarknet_fixture: bytes):
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=agmarknet_fixture, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    assert df["price_modal"].dtype == "float64"
    assert (df["price_modal"] > 0).all()


@respx.mock
def test_parse_date_is_datetime(connector: AgMarkNetConnector, agmarknet_fixture: bytes):
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=agmarknet_fixture, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    assert pd.api.types.is_datetime64_any_dtype(df["date"])


@respx.mock
def test_parse_grade_column_present(connector: AgMarkNetConnector, agmarknet_fixture: bytes):
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=agmarknet_fixture, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    assert "grade" in df.columns


@respx.mock
def test_unit_raw_is_quintal(connector: AgMarkNetConnector, agmarknet_fixture: bytes):
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=agmarknet_fixture, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    assert (df["unit_raw"] == "quintal").all()


@respx.mock
def test_empty_records_returns_empty_df(connector: AgMarkNetConnector):
    empty = json.dumps({"total": 0, "count": 0, "records": []}).encode()
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=empty, headers={"content-type": "application/json"})
    )
    fetch_results = connector.fetch_raw()
    df = connector.parse(fetch_results[0])
    assert df.empty


# ---------------------------------------------------------------------------
# Pagination
# ---------------------------------------------------------------------------

@respx.mock
def test_pagination_fetches_all_pages(connector: AgMarkNetConnector, agmarknet_fixture: bytes):
    page1 = make_page(agmarknet_fixture, total=105, count=100)  # full page
    page2 = make_page(agmarknet_fixture, total=105, count=5)   # partial last page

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
def test_partial_last_page_terminates_loop(connector: AgMarkNetConnector, agmarknet_fixture: bytes):
    page1 = make_page(agmarknet_fixture, total=999, count=100)  # full page
    page2 = make_page(agmarknet_fixture, total=999, count=3)    # partial → stop

    route = respx.get(url__startswith=_BASE_URL).mock(side_effect=[
        _json_response(page1),
        _json_response(page2),
    ])

    results = connector.fetch_raw()

    assert len(results) == 2
    assert route.call_count == 2  # no spurious 3rd request


@respx.mock
def test_empty_date_returns_one_fetch_result_and_empty_df(connector: AgMarkNetConnector):
    empty = {"total": 0, "count": 0, "records": []}
    respx.get(url__startswith=_BASE_URL).mock(return_value=_json_response(empty))

    results = connector.fetch_raw()
    assert len(results) == 1  # still record the request in manifest

    df = connector.parse(results[0])
    assert df.empty


@respx.mock
def test_api_key_not_in_manifest_params(connector: AgMarkNetConnector, agmarknet_fixture: bytes):
    respx.get(url__startswith=_BASE_URL).mock(
        return_value=Response(200, content=agmarknet_fixture, headers={"content-type": "application/json"})
    )
    results = connector.fetch_raw()
    assert "api-key" not in results[0].params

from __future__ import annotations

import json
from datetime import date as date_type, datetime, timezone
from pathlib import Path

import pandas as pd
import pytest
import respx
from httpx import Response

from src.config import PipelineConfig
from src.connectors.imd_weather import IMDWeatherConnector, _ARCHIVE_URL
from src.connectors.base import FetchResult
from src.normalize.tables import DISTRICT_CENTROIDS, LGD_CODES

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

FIXTURE_PATH = Path(__file__).parent.parent / "fixtures" / "imd_weather" / "sample_mumbai_jun2024.json"


def _json_response(data: dict) -> Response:
    return Response(200, json=data, headers={"content-type": "application/json"})


def _make_fetch_result(raw: dict, district: str = "Mumbai Suburban") -> FetchResult:
    return FetchResult(
        url=_ARCHIVE_URL,
        params={"district": district, "lgd_code": LGD_CODES[district]},
        raw_bytes=json.dumps(raw).encode(),
        content_type="application/json",
        fetched_at=datetime.now(timezone.utc),
        http_status=200,
        response_headers={},
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def fixture_bytes() -> bytes:
    return FIXTURE_PATH.read_bytes()


@pytest.fixture()
def fixture_body(fixture_bytes: bytes) -> dict:
    return json.loads(fixture_bytes)


@pytest.fixture()
def connector(tmp_path: Path) -> IMDWeatherConnector:
    cfg = PipelineConfig(
        data_root=tmp_path / "data",
        manifests_root=tmp_path / "manifests",
        dry_run=True,
        log_level="WARNING",
    )
    return IMDWeatherConnector(config=cfg, target_date=date_type(2024, 6, 1))


# ---------------------------------------------------------------------------
# parse() tests
# ---------------------------------------------------------------------------

def test_parse_returns_expected_columns(connector: IMDWeatherConnector, fixture_body: dict):
    fr = _make_fetch_result(fixture_body)
    df = connector.parse(fr)
    expected = {
        "date", "temp_max_c", "temp_min_c", "rainfall_mm", "et0_mm",
        "lat", "lon", "district_raw", "lgd_code", "_fetch_url", "_fetched_at",
    }
    assert expected.issubset(set(df.columns))


def test_parse_row_count_matches_dates(connector: IMDWeatherConnector, fixture_body: dict):
    fr = _make_fetch_result(fixture_body)
    df = connector.parse(fr)
    assert len(df) == 3  # fixture has 3 days


def test_parse_date_is_datetime(connector: IMDWeatherConnector, fixture_body: dict):
    fr = _make_fetch_result(fixture_body)
    df = connector.parse(fr)
    assert pd.api.types.is_datetime64_any_dtype(df["date"])


def test_parse_null_precipitation_coerced_to_zero(connector: IMDWeatherConnector, fixture_body: dict):
    body = dict(fixture_body)
    body["daily"] = dict(body["daily"])
    body["daily"]["precipitation_sum"] = [None, 1.5, None]
    fr = _make_fetch_result(body)
    df = connector.parse(fr)
    assert df.loc[0, "rainfall_mm"] == 0.0
    assert df.loc[1, "rainfall_mm"] == 1.5
    assert df.loc[2, "rainfall_mm"] == 0.0


def test_parse_district_raw_from_params(connector: IMDWeatherConnector, fixture_body: dict):
    fr = _make_fetch_result(fixture_body, district="Pune")
    df = connector.parse(fr)
    assert (df["district_raw"] == "Pune").all()


def test_parse_lgd_code_is_int(connector: IMDWeatherConnector, fixture_body: dict):
    fr = _make_fetch_result(fixture_body)
    df = connector.parse(fr)
    assert df["lgd_code"].dtype in (int, "int64", "int32", object)
    assert int(df.loc[0, "lgd_code"]) == LGD_CODES["Mumbai Suburban"]


def test_empty_response_returns_empty_df(connector: IMDWeatherConnector):
    body = {"daily": {"time": []}}
    fr = _make_fetch_result(body)
    df = connector.parse(fr)
    assert df.empty


# ---------------------------------------------------------------------------
# fetch_raw() tests
# ---------------------------------------------------------------------------

@respx.mock
def test_fetch_raw_issues_36_requests(connector: IMDWeatherConnector, fixture_bytes: bytes):
    route = respx.get(_ARCHIVE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    results = connector.fetch_raw()
    assert len(results) == 36
    assert route.call_count == 36


@respx.mock
def test_fetch_raw_lgd_code_in_params(connector: IMDWeatherConnector, fixture_bytes: bytes):
    respx.get(_ARCHIVE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    results = connector.fetch_raw()
    for r in results:
        assert isinstance(r.params["lgd_code"], int)
        assert r.params["lgd_code"] > 0


@respx.mock
def test_fetch_raw_district_key_in_params(connector: IMDWeatherConnector, fixture_bytes: bytes):
    respx.get(_ARCHIVE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    results = connector.fetch_raw()
    districts = {r.params["district"] for r in results}
    assert districts == set(DISTRICT_CENTROIDS.keys())


@respx.mock
def test_fetch_raw_all_200(connector: IMDWeatherConnector, fixture_bytes: bytes):
    respx.get(_ARCHIVE_URL).mock(
        return_value=Response(200, content=fixture_bytes, headers={"content-type": "application/json"})
    )
    results = connector.fetch_raw()
    assert all(r.http_status == 200 for r in results)

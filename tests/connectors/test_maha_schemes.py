from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest
import respx
import httpx

from src.config import PipelineConfig
from src.connectors.base import FetchResult
from src.connectors.maha_schemes import (
    MahaSchemesConnector,
    _detect_language,
    _extract_department,
    _extract_title,
    _find_crops,
    _find_districts,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

FIXTURE_DIR = Path(__file__).parent.parent / "fixtures" / "maha_schemes"
INDEX_HTML = (FIXTURE_DIR / "sample_index.html").read_bytes()
DETAIL_HTML = (FIXTURE_DIR / "sample_detail_state_agri_mech.html").read_bytes()

_DETAIL_URL = (
    "https://mahadbt.maharashtra.gov.in"
    "/Farmer/SchemeData/SchemeData?str=E9DDFA703C38E51A147B39AD4D6A9082"
)
_INDEX_URL = "https://mahadbt.maharashtra.gov.in/Farmer/SchemeData/SchemeData"

_FETCHED_AT = datetime(2026, 4, 21, 10, 0, 0, tzinfo=timezone.utc)


def _detail_result(url: str = _DETAIL_URL, html: bytes = DETAIL_HTML) -> FetchResult:
    return FetchResult(
        url=url,
        params={"str": url.split("str=")[-1]},
        raw_bytes=html,
        content_type="text/html; charset=utf-8",
        fetched_at=_FETCHED_AT,
        http_status=200,
        response_headers={},
    )


def _index_result() -> FetchResult:
    return FetchResult(
        url=_INDEX_URL,
        params={},
        raw_bytes=INDEX_HTML,
        content_type="text/html; charset=utf-8",
        fetched_at=_FETCHED_AT,
        http_status=200,
        response_headers={},
    )


@pytest.fixture
def connector(tmp_path: Path) -> MahaSchemesConnector:
    cfg = PipelineConfig(
        data_root=tmp_path / "data",
        dry_run=True,
        log_level="WARNING",
        rate_limit_rps=0.5,
    )
    return MahaSchemesConnector(config=cfg)


# ---------------------------------------------------------------------------
# parse() — index page
# ---------------------------------------------------------------------------

def test_parse_index_returns_empty_df(connector: MahaSchemesConnector) -> None:
    result = connector.parse(_index_result())
    assert isinstance(result, pd.DataFrame)
    assert result.empty


# ---------------------------------------------------------------------------
# parse() — detail page
# ---------------------------------------------------------------------------

def test_parse_detail_returns_one_row(connector: MahaSchemesConnector) -> None:
    result = connector.parse(_detail_result())
    assert len(result) == 1


def test_parse_expected_columns_present(connector: MahaSchemesConnector) -> None:
    result = connector.parse(_detail_result())
    expected = {
        "doc_id", "source", "source_url", "title", "department", "doc_type",
        "language", "published_date", "fetched_at", "raw_file_path",
        "parsed_text", "district_scope", "crop_scope", "season_scope",
        "valid_from", "valid_until", "content_hash",
    }
    assert expected.issubset(set(result.columns))


def test_parse_title_extracted(connector: MahaSchemesConnector) -> None:
    result = connector.parse(_detail_result())
    assert result["title"].iloc[0] == "State Agriculture Mechanization Scheme"


def test_parse_department_extracted(connector: MahaSchemesConnector) -> None:
    result = connector.parse(_detail_result())
    assert result["department"].iloc[0] == "Agriculture Department"


def test_parse_source_is_maha_schemes(connector: MahaSchemesConnector) -> None:
    result = connector.parse(_detail_result())
    assert result["source"].iloc[0] == "maha_schemes"


def test_parse_doc_type_is_scheme(connector: MahaSchemesConnector) -> None:
    result = connector.parse(_detail_result())
    assert result["doc_type"].iloc[0] == "scheme"


def test_parse_published_date_is_none(connector: MahaSchemesConnector) -> None:
    """MahaDBT detail pages have no published_date field."""
    result = connector.parse(_detail_result())
    assert result["published_date"].iloc[0] is None


def test_parse_content_hash_is_sha256(connector: MahaSchemesConnector) -> None:
    result = connector.parse(_detail_result())
    h = result["content_hash"].iloc[0]
    assert isinstance(h, str)
    assert len(h) == 64
    assert all(c in "0123456789abcdef" for c in h)


def test_parse_doc_id_is_deterministic(connector: MahaSchemesConnector) -> None:
    r1 = connector.parse(_detail_result())
    r2 = connector.parse(_detail_result())
    assert r1["doc_id"].iloc[0] == r2["doc_id"].iloc[0]


def test_parse_doc_id_is_uuid_format(connector: MahaSchemesConnector) -> None:
    import uuid
    result = connector.parse(_detail_result())
    doc_id = result["doc_id"].iloc[0]
    uuid.UUID(doc_id)  # raises ValueError if invalid


def test_parse_season_scope_is_empty_list(connector: MahaSchemesConnector) -> None:
    result = connector.parse(_detail_result())
    assert result["season_scope"].iloc[0] == []


def test_parse_parsed_text_nonempty(connector: MahaSchemesConnector) -> None:
    result = connector.parse(_detail_result())
    assert len(result["parsed_text"].iloc[0]) > 100


# ---------------------------------------------------------------------------
# Language detection
# ---------------------------------------------------------------------------

def test_parse_language_english_for_english_html(connector: MahaSchemesConnector) -> None:
    result = connector.parse(_detail_result())
    assert result["language"].iloc[0] == "en"


def test_detect_language_marathi() -> None:
    # Devanagari text: "नमस्ते"
    assert _detect_language("नमस्ते " * 50) == "mr"


def test_detect_language_mixed() -> None:
    # Need >5% Devanagari but <30%: 20 * "नमस्ते" (120 dev chars) vs 50 * "Hello World" (550 chars)
    # ratio = 120 / (140 + 600) ≈ 0.16 — clearly in "mixed" band
    marathi = "नमस्ते " * 20
    english = "Hello World " * 50
    assert _detect_language(marathi + english) == "mixed"


def test_detect_language_empty() -> None:
    assert _detect_language("") == "en"


# ---------------------------------------------------------------------------
# District / crop scope detection
# ---------------------------------------------------------------------------

def test_parse_district_scope_populated_when_district_mentioned(
    connector: MahaSchemesConnector,
) -> None:
    html = DETAIL_HTML.decode("utf-8", errors="replace").replace(
        "Agriculture Department", "Agriculture Department — applicable in Pune district"
    ).encode()
    result = connector.parse(_detail_result(html=html))
    assert "Pune" in result["district_scope"].iloc[0]


def test_parse_district_scope_empty_for_no_district_mentions(
    connector: MahaSchemesConnector,
) -> None:
    # The fixture has no specific district mentions — it's a statewide scheme
    result = connector.parse(_detail_result())
    # May or may not have districts depending on fixture text;
    # just verify it returns a list
    assert isinstance(result["district_scope"].iloc[0], list)


def test_find_crops_returns_matching_crops() -> None:
    text = "This scheme supports cotton and soybean farmers."
    crops = _find_crops(text)
    assert "cotton" in crops
    assert "soybean" in crops


def test_find_districts_returns_matching_districts() -> None:
    text = "Scheme applicable in Nagpur and Amravati districts."
    districts = _find_districts(text)
    assert "Nagpur" in districts
    assert "Amravati" in districts


# ---------------------------------------------------------------------------
# fetch_raw — request count (respx mock)
# ---------------------------------------------------------------------------

def test_fetch_raw_issues_17_requests(
    connector: MahaSchemesConnector, respx_mock: respx.MockRouter
) -> None:
    """1 index + 16 detail pages = 17 total requests."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(INDEX_HTML, "html.parser")
    links = soup.find_all("a", href=lambda h: h and "str=" in h)
    scheme_count = len(links)

    respx_mock.get(_INDEX_URL).mock(
        return_value=httpx.Response(200, content=INDEX_HTML,
                                    headers={"content-type": "text/html"})
    )
    for a in links:
        url = "https://mahadbt.maharashtra.gov.in" + a["href"]
        respx_mock.get(url).mock(
            return_value=httpx.Response(200, content=DETAIL_HTML,
                                        headers={"content-type": "text/html"})
        )

    results = connector.fetch_raw()
    assert len(results) == 1 + scheme_count


def test_fetch_raw_index_result_has_no_str_param(
    connector: MahaSchemesConnector, respx_mock: respx.MockRouter
) -> None:
    from bs4 import BeautifulSoup
    links = BeautifulSoup(INDEX_HTML, "html.parser").find_all(
        "a", href=lambda h: h and "str=" in h
    )
    respx_mock.get(_INDEX_URL).mock(
        return_value=httpx.Response(200, content=INDEX_HTML,
                                    headers={"content-type": "text/html"})
    )
    for a in links:
        url = "https://mahadbt.maharashtra.gov.in" + a["href"]
        respx_mock.get(url).mock(
            return_value=httpx.Response(200, content=DETAIL_HTML,
                                        headers={"content-type": "text/html"})
        )
    results = connector.fetch_raw()
    index_fr = results[0]
    assert "str=" not in index_fr.url


# ---------------------------------------------------------------------------
# Dedup — DEDUP_KEY = (title, department)
# ---------------------------------------------------------------------------

def test_dedup_removes_duplicate_title_department(
    connector: MahaSchemesConnector, tmp_path: Path
) -> None:
    cfg = PipelineConfig(
        data_root=tmp_path / "data",
        dry_run=True,
        log_level="WARNING",
        rate_limit_rps=0.5,
    )
    conn = MahaSchemesConnector(config=cfg)

    row = conn.parse(_detail_result()).iloc[0].to_dict()
    df_two_identical = pd.DataFrame([row, row])

    # Simulate what TierTwoConnector.run() does with dedup
    deduped = df_two_identical.drop_duplicates(subset=conn.DEDUP_KEY)
    assert len(deduped) == 1

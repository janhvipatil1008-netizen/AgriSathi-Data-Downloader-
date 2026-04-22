"""
Tests for PopIcarConnector — no network calls.

Fixtures used:
  tests/fixtures/pop_icar/2025-English_20250808061909.pdf  (8 pages, text-extractable)
  tests/fixtures/pop_icar/10. Cotton_20200110053832.pdf    (6 pages, garbled OCR)
"""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx
import pandas as pd
import pytest
import respx

from src.config import PipelineConfig
from src.connectors.base import FetchResult
from src.connectors.pop_icar import PopIcarConnector

# ---------------------------------------------------------------------------
# Fixture paths and bytes
# ---------------------------------------------------------------------------

FIXTURE_DIR = Path(__file__).parent.parent / "fixtures" / "pop_icar"
PDF_ANNUAL = (FIXTURE_DIR / "2025-English_20250808061909.pdf").read_bytes()
PDF_COTTON = (FIXTURE_DIR / "10. Cotton_20200110053832.pdf").read_bytes()

_INDEX_URL = "https://mpkv.ac.in/Research/ResearchTechRecomm"
_PDF_BASE = "https://mpkv.ac.in/Uploads/Research/"
_ANNUAL_FILENAME = "2025-English_20250808061909.pdf"
_COTTON_FILENAME = "10. Cotton_20200110053832.pdf"
_ANNUAL_URL = _PDF_BASE + _ANNUAL_FILENAME
_COTTON_URL = _PDF_BASE + _COTTON_FILENAME

_FETCHED_AT = datetime(2026, 4, 21, 10, 0, 0, tzinfo=UTC)

# ---------------------------------------------------------------------------
# Minimal PDF that pdfplumber opens but extracts < 100 chars (simulates scan)
# ---------------------------------------------------------------------------

_MINIMAL_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]>>endobj\n"
    b"xref\n"
    b"0 4\n"
    b"0000000000 65535 f \n"
    b"0000000009 00000 n \n"
    b"0000000058 00000 n \n"
    b"0000000115 00000 n \n"
    b"trailer<</Size 4/Root 1 0 R>>\n"
    b"startxref\n"
    b"190\n"
    b"%%EOF"
)

# ---------------------------------------------------------------------------
# HTML index page with 18 PDF hrefs in ~/../../Uploads/Research/ format
# ---------------------------------------------------------------------------

_PDF_FILENAMES = [
    "2025-English_20250808061909.pdf",
    "2025-Marathi_20250808051343.pdf",
    "2024-English_20240710090000.pdf",
    "2024-Marathi_20240710080000.pdf",
    "2023-English_20230601120000.pdf",
    "2023-Marathi_20230601110000.pdf",
    "2022-English_20220515100000.pdf",
    "2022-Marathi_20220515090000.pdf",
    "1. Paddy_20200110040000.pdf",
    "2. Pearlmillet_20200110041000.pdf",
    "3. Sorghum_20200110042000.pdf",
    "4. Wheat_20200110043000.pdf",
    "5. Maize_20200110044000.pdf",
    "6. Soybean_20200110045000.pdf",
    "7. Sunflower_20200110050000.pdf",
    "8. Sugarcane_20200110051000.pdf",
    "9. Groundnut_20200110052000.pdf",
    "10. Cotton_20200110053832.pdf",
]
assert len(_PDF_FILENAMES) == 18


def _build_index_html() -> bytes:
    hrefs = "\n".join(
        f'<a href="~/../../Uploads/Research/{fn}">{fn}</a>'
        for fn in _PDF_FILENAMES
    )
    return f"<html><body>{hrefs}</body></html>".encode()


_INDEX_HTML = _build_index_html()

# ---------------------------------------------------------------------------
# Helper constructors
# ---------------------------------------------------------------------------


def _annual_fetch_result() -> FetchResult:
    return FetchResult(
        url=_ANNUAL_URL,
        params={},
        raw_bytes=PDF_ANNUAL,
        content_type="application/pdf",
        fetched_at=_FETCHED_AT,
        http_status=200,
        response_headers={},
    )


def _cotton_fetch_result() -> FetchResult:
    return FetchResult(
        url=_COTTON_URL,
        params={},
        raw_bytes=PDF_COTTON,
        content_type="application/pdf",
        fetched_at=_FETCHED_AT,
        http_status=200,
        response_headers={},
    )


def _index_fetch_result() -> FetchResult:
    return FetchResult(
        url=_INDEX_URL,
        params={},
        raw_bytes=_INDEX_HTML,
        content_type="text/html; charset=utf-8",
        fetched_at=_FETCHED_AT,
        http_status=200,
        response_headers={},
    )


# ---------------------------------------------------------------------------
# Pytest fixture: connector instance
# ---------------------------------------------------------------------------


@pytest.fixture
def connector(tmp_path: Path) -> PopIcarConnector:
    cfg = PipelineConfig(
        data_root=tmp_path / "data",
        dry_run=True,
        log_level="WARNING",
        rate_limit_rps=1.0,
    )
    return PopIcarConnector(config=cfg)


# ---------------------------------------------------------------------------
# 1. test_parse_annual_pdf_returns_one_row
# ---------------------------------------------------------------------------


def test_parse_annual_pdf_returns_one_row(connector: PopIcarConnector) -> None:
    result = connector.parse(_annual_fetch_result())
    assert isinstance(result, pd.DataFrame)
    assert len(result) == 1


# ---------------------------------------------------------------------------
# 2. test_parse_year_extracted
# ---------------------------------------------------------------------------


def test_parse_year_extracted(connector: PopIcarConnector) -> None:
    result = connector.parse(_annual_fetch_result())
    assert result["edition_year"].iloc[0] == 2025


# ---------------------------------------------------------------------------
# 3. test_parse_language_english
# ---------------------------------------------------------------------------


def test_parse_language_english(connector: PopIcarConnector) -> None:
    result = connector.parse(_annual_fetch_result())
    assert result["language"].iloc[0] == "en"


# ---------------------------------------------------------------------------
# 4. test_parse_language_marathi_from_filename
# ---------------------------------------------------------------------------


def test_parse_language_marathi_from_filename(connector: PopIcarConnector) -> None:
    fr = FetchResult(
        url=_PDF_BASE + "2025-Marathi_20250808051343.pdf",
        params={},
        raw_bytes=PDF_ANNUAL,  # reuse any valid PDF bytes
        content_type="application/pdf",
        fetched_at=_FETCHED_AT,
        http_status=200,
        response_headers={},
    )
    result = connector.parse(fr)
    assert result["language"].iloc[0] == "mr"


# ---------------------------------------------------------------------------
# 5. test_parse_per_crop_filename_extracts_crop_raw
# ---------------------------------------------------------------------------


def test_parse_per_crop_filename_extracts_crop_raw(connector: PopIcarConnector) -> None:
    result = connector.parse(_cotton_fetch_result())
    assert result["crop_raw"].iloc[0] == "Cotton"


# ---------------------------------------------------------------------------
# 6. test_parse_annual_filename_crop_raw_is_none
# ---------------------------------------------------------------------------


def test_parse_annual_filename_crop_raw_is_none(connector: PopIcarConnector) -> None:
    result = connector.parse(_annual_fetch_result())
    assert result["crop_raw"].iloc[0] is None


# ---------------------------------------------------------------------------
# 7. test_parse_content_hash_is_sha256
# ---------------------------------------------------------------------------


def test_parse_content_hash_is_sha256(connector: PopIcarConnector) -> None:
    result = connector.parse(_annual_fetch_result())
    h = result["content_hash"].iloc[0]
    assert isinstance(h, str)
    assert len(h) == 64
    assert all(c in "0123456789abcdef" for c in h)


# ---------------------------------------------------------------------------
# 8. test_parse_doc_id_is_deterministic
# ---------------------------------------------------------------------------


def test_parse_doc_id_is_deterministic(connector: PopIcarConnector) -> None:
    r1 = connector.parse(_annual_fetch_result())
    r2 = connector.parse(_annual_fetch_result())
    assert r1["doc_id"].iloc[0] == r2["doc_id"].iloc[0]


# ---------------------------------------------------------------------------
# 9. test_parse_page_count_correct
# ---------------------------------------------------------------------------


def test_parse_page_count_correct(connector: PopIcarConnector) -> None:
    result = connector.parse(_annual_fetch_result())
    assert result["page_count"].iloc[0] == 8


# ---------------------------------------------------------------------------
# 10. test_parse_scanned_pdf_full_text_is_none
# ---------------------------------------------------------------------------


def test_parse_scanned_pdf_full_text_is_none(connector: PopIcarConnector) -> None:
    fr = FetchResult(
        url=_PDF_BASE + "scanned_20200101000000.pdf",
        params={},
        raw_bytes=_MINIMAL_PDF,
        content_type="application/pdf",
        fetched_at=_FETCHED_AT,
        http_status=200,
        response_headers={},
    )
    result = connector.parse(fr)
    assert result["parsed_text"].iloc[0] is None


# ---------------------------------------------------------------------------
# 11. test_parse_crop_scope_populated
# ---------------------------------------------------------------------------


def test_parse_crop_scope_populated(connector: PopIcarConnector) -> None:
    result = connector.parse(_annual_fetch_result())
    crop_scope = result["crop_scope"].iloc[0]
    assert isinstance(crop_scope, list)
    assert len(crop_scope) > 0
    # 2025 English text mentions paddy, wheat, cotton, soybean
    assert "paddy" in crop_scope
    assert "wheat" in crop_scope


# ---------------------------------------------------------------------------
# 12. test_fetch_raw_skips_html_response
# ---------------------------------------------------------------------------


def test_fetch_raw_skips_html_response(
    connector: PopIcarConnector, respx_mock: respx.MockRouter
) -> None:
    """One PDF URL returns text/html (Joomla error) — must not appear in results."""
    # Build an index with 2 PDFs
    two_pdf_html = (
        b"<html><body>"
        b'<a href="~/../../Uploads/Research/2025-English_20250808061909.pdf">A</a>'
        b'<a href="~/../../Uploads/Research/2025-Marathi_20250808051343.pdf">B</a>'
        b"</body></html>"
    )
    respx_mock.get(_INDEX_URL).mock(
        return_value=httpx.Response(
            200,
            content=two_pdf_html,
            headers={"content-type": "text/html"},
        )
    )
    # First PDF returns valid PDF bytes
    respx_mock.get(_PDF_BASE + "2025-English_20250808061909.pdf").mock(
        return_value=httpx.Response(
            200,
            content=PDF_ANNUAL,
            headers={"content-type": "application/pdf"},
        )
    )
    # Second PDF returns HTML (Joomla error)
    respx_mock.get(_PDF_BASE + "2025-Marathi_20250808051343.pdf").mock(
        return_value=httpx.Response(
            200,
            content=b"<html>Joomla Error</html>",
            headers={"content-type": "text/html; charset=utf-8"},
        )
    )

    results = connector.fetch_raw()
    urls = [fr.url for fr in results]
    # Index page + 1 valid PDF only (Joomla PDF excluded)
    assert len(results) == 2
    assert any(_ANNUAL_FILENAME in u for u in urls)
    assert not any("Marathi" in u for u in urls)


# ---------------------------------------------------------------------------
# 13. test_fetch_raw_count
# ---------------------------------------------------------------------------


def test_fetch_raw_count(
    connector: PopIcarConnector, respx_mock: respx.MockRouter
) -> None:
    """Mock index + 18 PDFs → 19 FetchResults (1 index + 18 PDFs)."""
    respx_mock.get(_INDEX_URL).mock(
        return_value=httpx.Response(
            200,
            content=_INDEX_HTML,
            headers={"content-type": "text/html"},
        )
    )
    for fn in _PDF_FILENAMES:
        url = _PDF_BASE + fn
        respx_mock.get(url).mock(
            return_value=httpx.Response(
                200,
                content=PDF_ANNUAL,
                headers={"content-type": "application/pdf"},
            )
        )

    results = connector.fetch_raw()
    assert len(results) == 19  # 1 index + 18 PDFs


# ---------------------------------------------------------------------------
# Bonus: index FetchResult produces empty DataFrame
# ---------------------------------------------------------------------------


def test_parse_index_returns_empty_df(connector: PopIcarConnector) -> None:
    result = connector.parse(_index_fetch_result())
    assert isinstance(result, pd.DataFrame)
    assert result.empty


# ---------------------------------------------------------------------------
# Bonus: DEDUP_KEY is source_url
# ---------------------------------------------------------------------------


def test_dedup_key_is_source_url(connector: PopIcarConnector) -> None:
    assert connector.DEDUP_KEY == ["source_url"]


# ---------------------------------------------------------------------------
# Bonus: department is constant
# ---------------------------------------------------------------------------


def test_parse_department_is_mpkv(connector: PopIcarConnector) -> None:
    result = connector.parse(_annual_fetch_result())
    assert result["department"].iloc[0] == "MPKV Rahuri"


# ---------------------------------------------------------------------------
# Bonus: doc_type is pop
# ---------------------------------------------------------------------------


def test_parse_doc_type_is_pop(connector: PopIcarConnector) -> None:
    result = connector.parse(_annual_fetch_result())
    assert result["doc_type"].iloc[0] == "pop"


# ---------------------------------------------------------------------------
# Bonus: district_scope is always empty list for PoP
# ---------------------------------------------------------------------------


def test_parse_district_scope_empty(connector: PopIcarConnector) -> None:
    result = connector.parse(_annual_fetch_result())
    assert result["district_scope"].iloc[0] == []


# ---------------------------------------------------------------------------
# Bonus: title strips timestamp suffix
# ---------------------------------------------------------------------------


def test_parse_title_strips_timestamp(connector: PopIcarConnector) -> None:
    result = connector.parse(_annual_fetch_result())
    assert result["title"].iloc[0] == "2025-English"

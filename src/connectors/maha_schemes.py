"""
Maharashtra government agricultural scheme connector — Tier 2 (RAG corpus).

Crawls the MahaDBT Farmer Schemes portal and extracts one document row per
scheme. Output is row-per-document, written to
data/clean/rag_documents/source=maha_schemes/data.parquet.

Fetch strategy:
  1 request  — GET index page, extract 16 detail-page URLs
  16 requests — GET each detail page (0.5 RPS; state portals are fragile)

Natural dedup key: (title, department) — opaque `str=` URL hashes change
across budget revisions; title + department is stable.

Chunking belongs to the Phase 3 RAG indexer, not this connector.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import ClassVar

import html2text
import pandas as pd
from bs4 import BeautifulSoup

from src.connectors.base import FetchResult
from src.connectors.tier2_base import TierTwoConnector
from src.normalize.tables import CROP_CANONICAL, DISTRICT_CANONICAL

_BASE_URL = "https://mahadbt.maharashtra.gov.in"
_INDEX_URL = _BASE_URL + "/Farmer/SchemeData/SchemeData"

_HTML2TEXT = html2text.HTML2Text()
_HTML2TEXT.ignore_links = False
_HTML2TEXT.ignore_images = True
_HTML2TEXT.body_width = 0  # no line-wrapping


class MahaSchemesConnector(TierTwoConnector):
    TIER: ClassVar[int] = 2
    DEDUP_KEY: ClassVar[list[str]] = ["title", "department"]

    def source_name(self) -> str:
        return "maha_schemes"

    # ------------------------------------------------------------------
    # fetch_raw — index + one request per detail page
    # ------------------------------------------------------------------

    def fetch_raw(self) -> list[FetchResult]:
        results: list[FetchResult] = []

        # Request 1: index page
        resp_index = self._http_get(_INDEX_URL)
        results.append(FetchResult(
            url=str(resp_index.request.url),
            params={},
            raw_bytes=resp_index.content,
            content_type=resp_index.headers.get("content-type", "text/html"),
            fetched_at=datetime.now(timezone.utc),
            http_status=resp_index.status_code,
            response_headers=dict(resp_index.headers),
        ))

        soup = BeautifulSoup(resp_index.content, "html.parser")
        detail_links = soup.find_all("a", href=lambda h: h and "str=" in h)

        if not detail_links:
            self.logger.warning("fetch.no_scheme_links_found", url=_INDEX_URL)

        # Requests 2–N: one per detail page (rate-limited to 0.5 RPS via config)
        for a in detail_links:
            href = a["href"]
            detail_url = _BASE_URL + href if href.startswith("/") else href
            resp = self._http_get(detail_url)

            # Detect session-expired body masquerading as HTTP 200
            if "session expired" in resp.text[:500].lower() or len(resp.content) < 1000:
                self.logger.warning("fetch.session_expired_or_empty", url=detail_url)

            results.append(FetchResult(
                url=str(resp.request.url),
                params={"str": href.split("str=")[-1]},
                raw_bytes=resp.content,
                content_type=resp.headers.get("content-type", "text/html"),
                fetched_at=datetime.now(timezone.utc),
                http_status=resp.status_code,
                response_headers=dict(resp.headers),
            ))

        return results

    # ------------------------------------------------------------------
    # parse — index returns empty; detail returns one document row
    # ------------------------------------------------------------------

    def parse(self, fetch_result: FetchResult) -> pd.DataFrame:
        # Index page has no `str=` query param
        if "str=" not in fetch_result.url:
            return pd.DataFrame()

        html_bytes = fetch_result.raw_bytes
        soup = BeautifulSoup(html_bytes, "html.parser")

        title = _extract_title(soup)
        department = _extract_department(soup)

        # Strip navbar chrome (contains all scheme names → false crop/district hits)
        # and footer before markdown conversion
        _strip_chrome(soup)
        parsed_text = _HTML2TEXT.handle(str(soup))
        content_hash = hashlib.sha256(parsed_text.encode()).hexdigest()
        doc_id = str(uuid.UUID(content_hash[:32]))

        row: dict = {
            "doc_id":         doc_id,
            "source":         self.source_name(),
            "source_url":     fetch_result.url,
            "title":          title,
            "department":     department,
            "doc_type":       "scheme",
            "language":       _detect_language(parsed_text),
            "published_date": None,
            "fetched_at":     fetch_result.fetched_at,
            "raw_file_path":  None,
            "parsed_text":    parsed_text,
            "district_scope": _find_districts(parsed_text),
            "crop_scope":     _find_crops(parsed_text),
            "season_scope":   [],
            "valid_from":     None,
            "valid_until":    None,
            "content_hash":   content_hash,
            "_fetch_url":     fetch_result.url,
            "_fetched_at":    fetch_result.fetched_at,
        }

        if not title:
            self.logger.warning("parse.empty_title_quarantined", url=fetch_result.url)
            row["_quarantine_reason"] = "empty_title"

        return pd.DataFrame([row])


# ------------------------------------------------------------------
# Private helpers
# ------------------------------------------------------------------

def _strip_chrome(soup: BeautifulSoup) -> None:
    """Remove MahaDBT navbar and footer before markdown conversion.

    The navbar (div.yamm) lists all scheme names — leaving it in poisons
    crop_scope and district_scope with false positives on every document.
    """
    for el in soup.find_all("div", class_="yamm"):
        el.decompose()
    for el in soup.find_all("footer"):
        el.decompose()


def _extract_title(soup: BeautifulSoup) -> str:
    h1 = soup.find("h1")
    return h1.get_text(strip=True) if h1 else ""


def _extract_department(soup: BeautifulSoup) -> str:
    for h3 in soup.find_all("h3"):
        if "department" in h3.get_text(strip=True).lower():
            p = h3.find_next_sibling("p")
            if p:
                return p.get_text(strip=True)
    return ""


def _detect_language(text: str) -> str:
    """Classify by Devanagari character ratio."""
    devanagari = sum(1 for c in text if "\u0900" <= c <= "\u097f")
    ratio = devanagari / max(len(text), 1)
    if ratio > 0.3:
        return "mr"
    if ratio > 0.05:
        return "mixed"
    return "en"


def _find_districts(text: str) -> list[str]:
    lower = text.lower()
    return sorted(d for d in DISTRICT_CANONICAL if d.lower() in lower)


def _find_crops(text: str) -> list[str]:
    lower = text.lower()
    return sorted(c for c in CROP_CANONICAL if c.lower() in lower)

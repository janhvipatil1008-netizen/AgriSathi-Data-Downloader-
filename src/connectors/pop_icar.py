"""
MPKV Rahuri Package of Practices connector — Tier 2 (RAG corpus).

Fetches annual crop recommendation PDFs published by Mahatma Phule Krishi
Vidyapeeth (MPKV), Rahuri — Maharashtra's primary agricultural university.
Each PDF is a Package of Practices (PoP) covering seed varieties, sowing
schedules, fertiliser, irrigation, and pest/disease management.

Source: https://mpkv.ac.in/Research/ResearchTechRecomm
SSL: verify=False required — mpkv.ac.in cert does not cover non-www host.

Fetch strategy:
  1 request  — GET index page, parse 18 PDF links
  18 requests — GET each PDF (1 req/sec, inherited rate limit)

Output: one row per PDF document, written to
data/clean/rag_documents/source=pop_icar/data.parquet.

DEDUP_KEY: ["source_url"] — same PDF URL = same document regardless of
fetch time.
"""
from __future__ import annotations

import hashlib
import io
import re
import uuid
from datetime import UTC, datetime
from typing import ClassVar

import httpx
import pandas as pd
import pdfplumber
from bs4 import BeautifulSoup

from src.connectors.base import FetchResult
from src.connectors.tier2_base import TierTwoConnector
from src.normalize.tables import CROP_CANONICAL

_INDEX_URL = "https://mpkv.ac.in/Research/ResearchTechRecomm"
_DEPT = "MPKV Rahuri"
_HREF_PREFIX = "~/../../Uploads/Research/"
_BASE_REPLACE_FROM = "~/../.."
_BASE_REPLACE_TO = "https://mpkv.ac.in"

# Timestamp suffix pattern: _YYYYMMDDHHMMSS at end of stem
_TIMESTAMP_RE = re.compile(r"_\d{14}$")


class PopIcarConnector(TierTwoConnector):
    TIER: ClassVar[int] = 2
    DEDUP_KEY: ClassVar[list[str]] = ["source_url"]

    def source_name(self) -> str:
        return "pop_icar"

    # ------------------------------------------------------------------
    # SSL override — mpkv.ac.in requires verify=False
    # ------------------------------------------------------------------

    def _build_http_client(self) -> httpx.Client:
        return httpx.Client(
            timeout=self.config.http_timeout_seconds,
            follow_redirects=True,
            verify=False,
            headers={"User-Agent": self.config.user_agent},
        )

    # ------------------------------------------------------------------
    # fetch_raw — index page + one request per PDF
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
            fetched_at=datetime.now(UTC),
            http_status=resp_index.status_code,
            response_headers=dict(resp_index.headers),
        ))

        soup = BeautifulSoup(resp_index.content, "html.parser")
        pdf_links = [
            a["href"]
            for a in soup.find_all("a", href=True)
            if a["href"].startswith(_HREF_PREFIX)
        ]

        if not pdf_links:
            self.logger.warning("fetch.no_pdf_links_found", url=_INDEX_URL)

        # Requests 2–N: one per PDF
        for href in pdf_links:
            pdf_url = href.replace(_BASE_REPLACE_FROM, _BASE_REPLACE_TO)
            resp = self._http_get(pdf_url)

            # Detect Joomla error page returning HTML with HTTP 200
            content_type = resp.headers.get("content-type", "")
            if content_type.startswith("text/html"):
                self.logger.warning(
                    "fetch.joomla_error_skipped",
                    url=pdf_url,
                    content_type=content_type,
                )
                continue

            results.append(FetchResult(
                url=str(resp.request.url),
                params={},
                raw_bytes=resp.content,
                content_type=content_type,
                fetched_at=datetime.now(UTC),
                http_status=resp.status_code,
                response_headers=dict(resp.headers),
            ))

        return results

    # ------------------------------------------------------------------
    # parse — index page returns empty; each PDF returns one row
    # ------------------------------------------------------------------

    def parse(self, fetch_result: FetchResult) -> pd.DataFrame:
        url = fetch_result.url

        # Index page — no document row
        if url.rstrip("/") == _INDEX_URL.rstrip("/"):
            return pd.DataFrame()

        filename = url.split("/")[-1]  # e.g. "2025-English_20250808061909.pdf"
        stem = filename.removesuffix(".pdf")

        # Edition year — first 4-digit sequence in filename
        year_match = re.search(r"(\d{4})", filename)
        edition_year = int(year_match.group(1)) if year_match else None

        # Language — "Marathi" anywhere in filename → "mr", else "en"
        language = "mr" if "marathi" in filename.lower() else "en"

        # Per-crop 2020 files: "10. Cotton_..." → crop_raw = "Cotton"
        crop_match = re.search(r"\d+\.\s*([A-Za-z ]+)_", filename)
        crop_raw = crop_match.group(1).strip() if crop_match else None

        # Title: filename stem without timestamp suffix
        title = _TIMESTAMP_RE.sub("", stem)

        # Extract PDF text
        try:
            with pdfplumber.open(io.BytesIO(fetch_result.raw_bytes)) as pdf:
                full_text: str | None = "\n".join(
                    page.extract_text() or "" for page in pdf.pages
                )
                page_count = len(pdf.pages)
        except Exception as exc:
            self.logger.warning("parse.pdf_open_failed", url=url, error=str(exc))
            full_text = None
            page_count = 0

        # Scanned PDF detection
        if full_text is not None and len(full_text.strip()) < 100:
            self.logger.warning(
                "parse.scanned_pdf_detected",
                url=url,
                text_length=len(full_text.strip()),
            )
            full_text = None

        # Content hash and doc_id
        if full_text is not None:
            content_hash = hashlib.sha256(full_text.encode()).hexdigest()
        else:
            content_hash = hashlib.sha256(fetch_result.raw_bytes).hexdigest()

        doc_id = str(uuid.UUID(content_hash[:32]))

        # Crop scope — case-insensitive substring match against CROP_CANONICAL
        crop_scope = _find_crops(full_text) if full_text else []

        return pd.DataFrame([{
            "doc_id":         doc_id,
            "source":         self.source_name(),
            "source_url":     url,
            "title":          title,
            "department":     _DEPT,
            "doc_type":       "pop",
            "language":       language,
            "edition_year":   edition_year,
            "crop_raw":       crop_raw,
            "published_date": None,
            "fetched_at":     fetch_result.fetched_at,
            "raw_file_path":  None,
            "parsed_text":    full_text,
            "page_count":     page_count,
            "district_scope": [],
            "crop_scope":     crop_scope,
            "season_scope":   [],
            "valid_from":     None,
            "valid_until":    None,
            "content_hash":   content_hash,
            "_fetch_url":     fetch_result.url,
            "_fetched_at":    fetch_result.fetched_at,
        }])


# ------------------------------------------------------------------
# Private helpers
# ------------------------------------------------------------------

def _find_crops(text: str) -> list[str]:
    lower = text.lower()
    return sorted(c for c in CROP_CANONICAL if c.lower() in lower)

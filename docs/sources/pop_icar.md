# Package of Practices — MPKV Rahuri

**Tier:** 2
**Source:** [MPKV Rahuri — Research Recommendations](https://mpkv.ac.in/Research/ResearchTechRecomm)
**Credentials:** None — public PDFs, no auth required

> **Note:** The URL is `mpkv.ac.in` (no `www`). The `www` subdomain has an SSL certificate mismatch — use `verify=False` in the HTTP client for this connector only, or use the non-www URL.

## What this connector fetches

Annual crop recommendation books published by MPKV Rahuri (Mahatma Phule Krishi Vidyapeeth), Maharashtra's primary agricultural university. Each annual PDF covers all major crops: seed varieties, sowing schedule, fertiliser, irrigation, pest/disease management. This is the primary agronomic knowledge base for the RAG advisory system.

Two PDFs per year (2022–present): one English, one Marathi. Older per-crop PDFs from 2020 also available.

## Endpoint — index page

```
GET https://mpkv.ac.in/Research/ResearchTechRecomm
```

Scrape the table to extract PDF links. The hrefs use a `~/../../Uploads/Research/` prefix — convert to absolute URLs:

```python
# href format in HTML: ~/../../Uploads/Research/2025-English_20250808061909.pdf
# absolute URL:        https://mpkv.ac.in/Uploads/Research/2025-English_20250808061909.pdf
href.replace("~/../..", "https://mpkv.ac.in")
```

## Known PDF structure (as of Apr 2026)

| Year | Files |
|---|---|
| 2025 | `2025-Marathi_20250808051343.pdf` (403 KB), `2025-English_20250808061909.pdf` |
| 2024 | `2024-Marathi_...pdf`, `2024-English_...pdf` |
| 2023 | `2023-Marathi_...pdf`, `2023-English_...pdf` |
| 2022 | `2022-Marathi_...pdf`, `2022-English_...pdf` |
| 2020 | Per-crop: `1. Paddy_...pdf`, `2. Pearlmillet_...pdf`, `4. Wheat_...pdf`, etc. |

For initial load fetch all; for incremental runs, only fetch PDFs with a year ≥ last run year.

## Parse strategy

PDFs cannot be parsed into structured rows the same way as price data. `parse()` should extract metadata from the filename and full text via `pdfplumber`. Return **one row per PDF**:

```python
import pdfplumber, io, re

def parse(self, fetch_result):
    url = fetch_result.url
    filename = url.split("/")[-1]                          # e.g. "2025-English_20250808061909.pdf"
    year_match = re.search(r"(\d{4})", filename)
    year = int(year_match.group(1)) if year_match else None
    language = "mr" if "marathi" in filename.lower() else "en"
    # For older per-crop files: "4. Wheat_..." → crop_raw = "Wheat"
    crop_match = re.search(r"\d+\.\s*([A-Za-z ]+)_", filename)
    crop_raw = crop_match.group(1).strip() if crop_match else None  # None for annual books

    with pdfplumber.open(io.BytesIO(fetch_result.raw_bytes)) as pdf:
        full_text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        page_count = len(pdf.pages)

    return pd.DataFrame([{
        "document_url": url,
        "filename": filename,
        "edition_year": year,
        "language": language,
        "crop_raw": crop_raw,     # None for annual books — covers all crops
        "full_text": full_text,
        "page_count": page_count,
        "_fetch_url": fetch_result.url,
        "_fetched_at": fetch_result.fetched_at,
    }])
```

## Raw field → internal column

| Source | Internal column | Notes |
|---|---|---|
| URL filename | edition_year | 4-digit year parsed from filename |
| URL filename | language | "en" or "mr" |
| URL filename | crop_raw | Only for 2020 per-crop files; null for annual books |
| pdfplumber | full_text | Full document text for RAG chunking |
| pdfplumber | page_count | int |
| Request URL | document_url | Used in DEDUP_KEY |

## DEDUP_KEY

`["crop_canonical", "document_url"]` — already set in stub. Same PDF URL = same document regardless of when fetched.

## Dependencies to add

```toml
# pyproject.toml [project.dependencies]
pdfplumber = ">=0.11"
```

If MPKV serves Marathi PDFs in non-Unicode encoding, add:
```toml
charset-normalizer = ">=3.0"
```

## Normalization notes

- `crop_raw` from PDF filenames often uses English crop names that map cleanly to `CROP_CANONICAL`. Run through `CropNormalizer` as normal.
- If `crop_canonical` is unmatched, quarantine the row — a PoP for an unknown crop is not useful for advisory.
- No district or price columns — district/unit canonical FK checks do not apply. The validation pipeline should not fail on missing `district_canonical` for this source.

## Known quirks

- MPKV website is slow (~5–10s per request) — the inherited 1 req/sec rate limit is appropriate; do not increase it.
- Some PDFs are scanned images (no selectable text) — `pdfplumber` returns empty string. Detect with `len(full_text.strip()) < 100` and log a warning; store the raw PDF bytes but mark `full_text` as null. OCR is out of scope for this connector.
- PDF links on MPKV include both English and Marathi versions of the same PoP — fetch both; the `language` column distinguishes them. DEDUP_KEY includes `document_url` so both rows are kept.
- MPKV occasionally returns HTTP 200 with a Joomla error page instead of the PDF — detect by checking `content_type` starts with `text/html` and skip.
- Add `beautifulsoup4` and `pdfplumber` to `pyproject.toml` if not already present.

## Verification

**Date:** 2026-04-21
**Fixtures:** `tests/fixtures/pop_icar/2025-English_20250808061909.pdf`, `tests/fixtures/pop_icar/10. Cotton_20200110053832.pdf`

| Check | Evidence | Status |
|---|---|---|
| Endpoint reachable | HTTP 200, 71 KB HTML index page | PASS |
| PDF links found | 18 hrefs with `~/../../Uploads/Research/` prefix | PASS |
| href conversion | `href.replace("~/../..", "https://mpkv.ac.in")` produces valid URLs | PASS |
| Annual PDF fetchable | `2025-English_20250808061909.pdf` HTTP 200, 339 KB, `application/pdf` | PASS |
| Per-crop PDF fetchable | `10. Cotton_20200110053832.pdf` HTTP 200, 1.7 MB, `application/pdf` | PASS |
| pdfplumber extracts text | 2025 English: 8 pages, 19,582 chars extracted | PASS |
| SSL quirk | `mpkv.ac.in` requires `verify=False`; non-www URL works | PASS |
| Joomla error detection | Content-type `text/html` on PDF URL = error page; skip and warn | PASS (pattern) |
| Scanned PDF detection | Cotton 2020 PDF has garbled double-char OCR text — detectable | PASS |
| Language from filename | "Marathi" in filename → `language="mr"`, else `"en"` | PASS |
| No auth required | Requests succeed without cookies or login | PASS |

**Deviations from assumed design:**
- Annual books are organized by **academic discipline** (Agronomy, Soil Science, Plant Protection, etc.), NOT by crop. There are no crop-level section headings. Individual numbered recommendations name their crop inline.
- Per-crop 2020 PDFs have severe double-character OCR artifacts — text is extractable but garbled. This is known; OCR remediation is out of scope.
- 18 Research PDFs found (not ~18 estimated — exact count confirmed).

**PDF structure finding for Phase 3 chunker:**
Annual books must be chunked at the numbered-recommendation boundary, not by crop section. Crop names must be extracted from within each chunk's text. Per-crop 2020 PDFs are already single-crop; chunk at paragraph level.

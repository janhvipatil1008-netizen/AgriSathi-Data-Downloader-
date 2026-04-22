# Maharashtra Agricultural Schemes — MahaDBT Portal

**Tier:** 2
**Source:** [MahaDBT Farmer Schemes](https://mahadbt.maharashtra.gov.in/Farmer/SchemeData/SchemeData)
**Credentials:** None — public portal, no API key required

## What this connector fetches

A catalogue of active Maharashtra government agricultural subsidy schemes with:
- Scheme name, scheme ID, sponsoring department
- Eligibility criteria (crop, farmer category, land holding)
- Benefit amount / subsidy percentage
- Application portal URL
- Last updated date

This feeds the RAG corpus so the advisory system can answer "what subsidies are available for soybean farmers in Latur?"

## Endpoint

**Verified 2026-04-19:** Server-rendered HTML (no AJAX). Use Option B directly.

**Step 1 — scheme index page:**
```
GET https://mahadbt.maharashtra.gov.in/Farmer/SchemeData/SchemeData
```
Returns 15 scheme links in the form:
```html
<a href="/Farmer/SchemeData/SchemeData?str=E9DDFA703C38E51A147B39AD4D6A9082">State Agriculture Mechanization Scheme</a>
```
The `str=` parameter is an opaque hash — not a sequential ID.

**Step 2 — scheme detail page (one per scheme):**
```
GET https://mahadbt.maharashtra.gov.in/Farmer/SchemeData/SchemeData?str={hash}
```
Returns ~100KB HTML with fields: scheme name, department name, eligibility (bullet list), required documents (bullet list), online registration instructions. Parse with BeautifulSoup.

## Supplementary source — krishi.maharashtra.gov.in

```
GET https://krishi.maharashtra.gov.in/1066/Schemes
```
Maharashtra Agriculture Department's own scheme listing. HTML only. Contains crop-specific schemes not on MahaDBT. Scrape as a second pass.

## Auth

No login required for public scheme listings. If a page redirects to a login, skip that scheme and log a warning — do not attempt to bypass auth.

## Raw fields to extract

| Field | Internal column | Notes |
|---|---|---|
| Scheme name | scheme_name | Full official name |
| Scheme ID / code | scheme_id | Used as DEDUP_KEY |
| Department | department_raw | e.g. "Agriculture", "Horticulture" |
| Benefit description | benefit_text | Free text — goes to RAG |
| Eligibility | eligibility_text | Free text — goes to RAG |
| Applicable crops | crops_raw | Comma-separated string or null |
| Application URL | application_url | Link to apply |
| Last updated | updated_at | Parse as datetime; may be absent |
| Source URL | _fetch_url | Auto-added by base |

## Parse strategy

`parse()` returns one row per scheme. If the source is HTML:
```python
from bs4 import BeautifulSoup
soup = BeautifulSoup(fetch_result.raw_bytes, "html.parser")
rows = soup.select("table.scheme-list tbody tr")
```

For RAG ingestion the `benefit_text` + `eligibility_text` fields are the primary content. Keep them as raw strings — do not truncate.

## DEDUP_KEY

`["scheme_id", "fetched_at"]` — already set in stub. Note: `fetched_at` is included because scheme content changes over time and you want each fetch preserved for RAG freshness tracking.

## Normalization notes

- `crops_raw` may contain crop names not in `CROP_CANONICAL` — quarantine only the crop FK, not the whole row. The scheme record is still useful even with unresolved crop names.
- `district_canonical` is not applicable here (schemes are state-wide or multi-district). Do not require district mapping for this connector.
- Layer 4 canonical FK check should be disabled or relaxed for this source — add a `SKIP_CANONICAL_CHECK = True` class variable if the validation pipeline supports it, otherwise accept higher quarantine rate.

## Known quirks

- MahaDBT occasionally returns HTTP 200 with an error message in the body ("Session expired") — detect by checking `len(records) == 0` after parse and log a warning.
- Scheme IDs are not stable across years — the same scheme may get a new ID after budget revision. Use scheme_name + department as a secondary key if needed.
- Some schemes are announced but not yet active — include them but add an `is_active` boolean from the status column.
- BeautifulSoup dependency: add `beautifulsoup4` to `pyproject.toml` `[project.dependencies]` if using Option B.

## Verification

**Date:** 2026-04-21
**Fixture:** `tests/fixtures/maha_schemes/sample_detail_state_agri_mech.html`

| Check | Evidence | Status |
|---|---|---|
| Endpoint reachable | HTTP 200 for index page, 116 KB | PASS |
| Scheme count | 16 `<a href="...?str=HASH">` links on index page | PASS |
| Detail page reachable | HTTP 200 for State Agriculture Mechanization Scheme, 112 KB | PASS |
| Title field | `<h1>` tag present, text = scheme name | PASS |
| Department field | `<h3>Department Name</h3><p>Agriculture Department</p>` pattern confirmed | PASS |
| Eligibility field | `<h3>Eligibility</h3>` + `<li>` items present | PASS |
| No published_date | No date field in HTML anywhere — field will always be None | PASS (deviation) |
| No auth required | Request succeeds without cookies or login | PASS |
| No AJAX | Full HTML served server-side; no JS rendering required | PASS |
| Rate limit safe | 17 req/run at 0.5 RPS = ~34 sec/run | PASS |
| Language | English only in current 16 schemes | PASS |

**Deviations from assumed design:**
- `published_date` is not available in the HTML — always None
- Scheme count is 16, not 15 as stated in source brief
- Index page `<li>` elements contain only the scheme title link — no department at index level; department is only on the detail page

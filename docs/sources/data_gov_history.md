# Historical Mandi Prices — OGD data.gov.in (Bulk)

**Tier:** 3
**Resource ID:** `35985678-0d79-46b4-9ed6-6f13308a1d24`
**Credentials:** `AGMARKNET_API_KEY` in `.env` (same key as agmarknet connector)

## Why a different resource ID from the live connector

The live `agmarknet` connector (`9ef84268...`) exposes only the current day — its
`filters[arrival_date]` is silently ignored for any historical date. This bulk resource
(`35985678...`) is a separate static dataset. Verified: **6.26 million Maharashtra records,
2010–Apr 2026, `filters[Arrival_Date]` works correctly.**

## Decision: Arrivals field absent

Neither this resource nor the live resource carries an `Arrivals` / `Arrivals_Tonnes` field.

**Decision: (a) Accept — price-only.** This pipeline's use-case is price advisory (what will
my crop fetch at market?), not supply-chain volume analysis. Arrival volumes are not needed
for that use-case. Backfill from IFPRI/CEDA or APY proxy is deferred — if volume is needed
later it belongs in a separate Tier-3 connector, not here.

## Decision: Grade field

`Grade` is always present and non-null. Values shift from `"FAQ"` (Fair Average Quality —
the OGD baseline grade code for pre-2024 records) to free-text grade names in 2024+
(e.g. `"Local"`, `"Super"`).

**Decision: store `grade_raw` as-is.** Cross-era grade comparisons require a
`grade_canonical` normalization table that does not yet exist. The connector is not
responsible for building it. A future normalizer can add `grade_canonical` to the clean
schema once the vocabulary is known.

## Endpoint

```
GET https://api.data.gov.in/resource/35985678-0d79-46b4-9ed6-6f13308a1d24
```

Full UUID required — `35985678` alone returns `"Meta not found"`.

## Complete field inventory

Verified across 50 records each from 2010, 2015, 2020, 2025, 2026.
No `Arrivals` or `Arrivals_Tonnes` field exists.

| API field | Internal column | Type (pre-Dec 2025) | Type (Dec 2025+) | Nullable | Coercion |
|---|---|---|---|---|---|
| `State` | `state_raw` | str | str | never | none |
| `District` | `district_raw` | str | str | never | none |
| `Market` | `market_name` | str | str | never | none |
| `Commodity` | `commodity_raw` | str | str | never | none |
| `Variety` | `variety` | str | str | never | none |
| `Grade` | `grade_raw` | str | str | never | store as-is; `"FAQ"` = Fair Average Quality |
| `Arrival_Date` | `date` | str DD/MM/YYYY | str DD/MM/YYYY | never | `pd.to_datetime(..., dayfirst=True)` |
| `Min_Price` | `price_min` | **str** | int | never | `pd.to_numeric(..., errors="coerce").astype(float)` |
| `Max_Price` | `price_max` | **str** | int | never | same |
| `Modal_Price` | `price_modal` | **str** | int | never | same |
| `Commodity_Code` | `commodity_code` | **str** | int | never | `str()` — opaque code, not arithmetic |

`unit_raw` hardcoded to `"quintal"`.

### Type-change cutoff

All three price fields and `Commodity_Code` are **strings through Nov 2025, integers from
Dec 2025 onwards** (verified monthly 2021–2026; cutoff pinned to Nov→Dec 2025 boundary).

**Critical implication:** a backfill batch spanning Nov→Dec 2025 will have mixed str/int
types in the same DataFrame column. `pd.to_numeric(errors="coerce")` handles this safely
since it operates column-wide after concatenation.

## Comparison to live connector (`agmarknet`)

| | Live (`9ef84268`) | Historical (`35985678`) |
|---|---|---|
| Date filter works | Today only | Any date ✓ |
| Field names | lowercase snake_case | PascalCase |
| Price types | always int | str pre-Dec 2025, int after |
| Extra field | — | `Commodity_Code` |
| Missing field | — | nothing missing |
| Total MH records | ~965/day | 6,267,797 |
| Date range | Today only | 2010 → ~2 weeks ago |

## Params

```python
params = {
    "api-key": self.config.agmarknet_api_key,
    "format": "json",
    "filters[State]": "Maharashtra",
    "filters[Arrival_Date]": date_str,   # DD/MM/YYYY — PascalCase key, same format as filter
    "limit": "100",
    "offset": str(offset),
}
```

## Pagination

Same dual-termination as the live connector. `total` is reliable on this resource
(verified: `01/01/2024` → `total=1024`, consistent across pages).

## Iteration strategy

```python
for date in date_range(start_date, end_date):
    offset = 0
    while True:
        fetch page → append FetchResult
        if len(records) < 100 or offset >= total: break
```

Add a `skip_existing` flag — check for `data/clean/data_gov_history/date={date}/`
before fetching that date.

## Constructor signature

```python
DataGovHistoryConnector(
    config=None,
    start_date: date = date(2010, 1, 1),
    end_date: date = date.today() - timedelta(days=14),  # ~2-week lag in bulk resource
)
```

## DEDUP_KEY

`["date", "district_canonical", "market_name", "crop_canonical"]` — set in stub.
Layer 7 dedup is critical: overlapping date ranges across runs produce duplicates.

## Known quirks

- **Full UUID required** — `35985678` alone returns "Meta not found".
- **Do not use `sort[Arrival_Date]=desc`** — full-table scan on 6.26M rows; always times out.
  Probe freshness with `filters[Arrival_Date]` on a known recent date instead.
- **Mixed price types within a single batch** — any batch spanning the Nov→Dec 2025 boundary
  will have str and int prices in the same page. `pd.to_numeric` handles this; do not attempt
  a type branch.
- **`Commodity_Code` type cutoff is earlier than price fields** — verified 2026-04-20:
  `Commodity_Code` is already `int` in March 2024 records but `str` in March 2010 records.
  The Nov→Dec 2025 cutoff applies to price fields only. `str()` coercion handles all cases.
- **`"FAQ"` in Grade is data, not missing** — it means Fair Average Quality (OGD baseline
  grade pre-2024). Do not treat it as null.
- `Dharashiv(Usmanabad)` district alias already added to `src/normalize/tables.py`.
- Data gaps (`total=0`) are normal for holidays and market closures.
- 2010 data is substantive (~894 records/day on 15/03/2010). Start backfills at 2010-01-01.

## Implementation notes (resolved design decisions)

**`skip_existing` — dropped.** The source brief described a `skip_existing` flag checking
`data/clean/data_gov_history/date={date}/` before fetching. This was dropped because
`BaseConnector._write_clean()` partitions by run_date, not data Arrival_Date, so the check
would never match. Re-fetch cost is trivial (~1–2s/day). Revisit when `BaseConnector` is
refactored to support per-data-date partitioning.

**Multi-day partition key.** Backfill runs land all dates in a single Parquet partition keyed
to run_date, not Arrival_Date. Query by the `date` column, not the partition path.
Fix deferred to a BaseConnector refactor when more time-series connectors exist.

**API key.** Use `config.agmarknet_api_key` — same key as live connector, same OGD platform.
Future rename to `ogd_api_key` when OGD connectors exceed 2.

## Verification

**Date:** 2026-04-20
**Fixture:** `tests/fixtures/data_gov_history/sample_march_2024.json`
(Maharashtra, `Arrival_Date=15/03/2024`, 5 records, total=1239)

| Check | Evidence | Status |
|---|---|---|
| Resource ID / full UUID required | `35985678` alone → "Meta not found"; full UUID works | PASS |
| State filter required | `filters[State]=Maharashtra` returns MH-only records | PASS |
| Date filter works on historical dates | `filters[Arrival_Date]=15/03/2024` → total=1239 | PASS |
| All 11 fields present (PascalCase) | `State`, `District`, `Market`, `Commodity`, `Variety`, `Grade`, `Arrival_Date`, `Min_Price`, `Max_Price`, `Modal_Price`, `Commodity_Code` confirmed in fixture | PASS |
| Date format DD/MM/YYYY in both filter and value | Filter key: `15/03/2024`; response value: `"Arrival_Date": "15/03/2024"` | PASS |
| Price fields str pre-Dec 2025 | `Min_Price`, `Max_Price`, `Modal_Price` are `str` in March 2024 fixture | PASS |
| Price fields int post-Dec 2025 | `Min_Price`, `Max_Price`, `Modal_Price` are `int` in Jan 2026 spot-check | PASS |
| `Commodity_Code` str in 2010 | Type `str` confirmed for `15/03/2010` spot-check | PASS |
| `Commodity_Code` int in 2024 | Type `int` confirmed in March 2024 fixture — **cutoff is earlier than price fields** | PASS (deviation noted) |
| `str()` coercion for `Commodity_Code` | Handles both str and int safely | PASS |
| `pd.to_numeric` for price coercion | Handles str/int/mixed safely; no type branching needed | PASS |
| Grade `"FAQ"` present and non-null | First fixture record has `"Grade": "FAQ"` | PASS |
| Arrivals field absent | Neither `Arrivals` nor `Arrivals_Tonnes` present in any record | PASS |
| Historical density 2010 | `15/03/2010` → total=894 | PASS |

**Deviations from assumed design:**
- `Commodity_Code` type cutoff is earlier than the price fields — it is already `int` by March 2024, not at the Nov→Dec 2025 boundary. `str()` coercion is still the correct handling.

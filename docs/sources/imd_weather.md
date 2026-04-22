# IMD Weather — Open-Meteo API

**Tier:** 1
**Source:** [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api)
**Credentials:** None — completely free, no API key required

## Why Open-Meteo instead of IMD directly

IMD's own APIs (imdpune.gov.in, city.imd.gov.in) are unreliable for programmatic access — no stable JSON endpoint, require manual download, or need institutional registration. Open-Meteo repackages ERA5 + ECMWF data at 0.25° resolution, covers all 36 MH districts via lat/lon, and returns structured JSON. Accuracy is equivalent to IMD district-level reports.

## Endpoint

```
GET https://archive-api.open-meteo.com/v1/archive
```

One request per district per date range. For daily data:

```python
params = {
    "latitude":   DISTRICT_CENTROIDS[district],   # see tables below
    "longitude":  DISTRICT_CENTROIDS[district],
    "start_date": "2026-04-18",   # YYYY-MM-DD
    "end_date":   "2026-04-18",
    "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,et0_fao_evapotranspiration",
    "timezone": "Asia/Kolkata",
}
```

Forecast (next 7 days) uses the same params but against:
```
GET https://api.open-meteo.com/v1/forecast
```

## Pagination

No pagination — one JSON response per request, `daily` key contains parallel arrays indexed by date. Loop over `DISTRICT_CENTROIDS` (36 entries) = 36 FetchResults per run.

## Raw response structure

```json
{
  "latitude": 19.07,
  "longitude": 72.87,
  "daily": {
    "time": ["2026-04-18"],
    "temperature_2m_max": [38.2],
    "temperature_2m_min": [26.1],
    "precipitation_sum": [0.0],
    "et0_fao_evapotranspiration": [6.4]
  }
}
```

## Raw field → internal column

| API field | Internal column | Notes |
|---|---|---|
| `daily.time[i]` | date | Parse as datetime |
| `daily.temperature_2m_max[i]` | temp_max_c | °C |
| `daily.temperature_2m_min[i]` | temp_min_c | °C |
| `daily.precipitation_sum[i]` | rainfall_mm | mm/day |
| `daily.et0_fao_evapotranspiration[i]` | et0_mm | mm/day, useful for irrigation advisory |
| `latitude` (from request) | lat | float |
| `longitude` (from request) | lon | float |

Add `district_raw` from the loop variable (the canonical district name used to look up centroid).

## District centroids

Add `DISTRICT_CENTROIDS: dict[str, tuple[float, float]]` to `src/normalize/tables.py` — 36 entries mapping canonical district name → `(lat, lon)`. Use district HQ coordinates. Example:

```python
DISTRICT_CENTROIDS = {
    "Ahmednagar":                  (19.09, 74.74),
    "Akola":                       (20.71, 77.00),
    "Amravati":                     (20.93, 77.75),
    "Aurangabad":                  (19.88, 75.34),   # use old name for geo lookup only
    "Beed":                        (18.99, 75.76),
    "Bhandara":                    (21.17, 79.65),
    "Buldhana":                    (20.53, 76.18),
    "Chandrapur":                  (19.96, 79.30),
    "Chhatrapati Sambhajinagar":   (19.88, 75.34),   # same coords as Aurangabad
    "Dhule":                       (20.90, 74.78),
    "Gadchiroli":                  (20.18, 80.00),
    "Gondia":                      (21.46, 80.20),
    "Hingoli":                     (19.72, 77.15),
    "Jalgaon":                     (21.01, 75.56),
    "Jalna":                       (19.84, 75.89),
    "Kolhapur":                    (16.70, 74.24),
    "Latur":                       (18.40, 76.56),
    "Mumbai City":                 (18.96, 72.82),
    "Mumbai Suburban":             (19.07, 72.87),
    "Nagpur":                      (21.15, 79.09),
    "Nanded":                      (19.16, 77.32),
    "Nandurbar":                   (21.37, 74.24),
    "Nashik":                      (20.00, 73.79),
    "Osmanabad":                   (18.18, 76.04),
    "Palghar":                     (19.70, 72.77),
    "Parbhani":                    (19.27, 76.78),
    "Pune":                        (18.52, 73.86),
    "Raigad":                      (18.52, 73.18),
    "Ratnagiri":                   (16.99, 73.30),
    "Sangli":                      (16.86, 74.57),
    "Satara":                      (17.69, 74.00),
    "Sindhudurg":                  (16.35, 73.67),
    "Solapur":                     (17.68, 75.90),
    "Thane":                       (19.22, 72.98),
    "Wardha":                      (20.75, 78.60),
    "Washim":                      (20.11, 77.13),
    "Yavatmal":                    (20.39, 78.12),
}
```

## DEDUP_KEY

`["date", "district_canonical"]` — already set in the stub.

## Known quirks

- `precipitation_sum` is `null` (not 0.0) on days with no rain data — coerce nulls to 0.0 in `parse()`
- Open-Meteo returns the closest grid point, not the exact lat/lon — acceptable for district-level advisory
- Rate limit: 10,000 requests/day on the free tier; 36 districts/day is well within that
- For forecast runs, `end_date` must be ≤ today+16; for archive runs, data lags ~5 days behind real-time

## Verification

**Date:** 2026-04-19
**Fixture:** `tests/fixtures/imd_weather/sample_mumbai_jun2024.json`

| Check | Evidence | Status |
|---|---|---|
| Endpoint reachable | HTTP 200 for Mumbai Suburban (lat=19.07, lon=72.87), 2024-06-01 to 2024-06-03 | PASS |
| All 4 daily fields present | `temperature_2m_max`, `temperature_2m_min`, `precipitation_sum`, `et0_fao_evapotranspiration` in response | PASS |
| Field types | All float or null — no string coercion needed | PASS |
| `precipitation_sum` non-null in monsoon fixture | Jun 2024 values: [0.8, 0.3, 0.7] — confirmed non-null; dry-day null case tested synthetically in test suite | PASS |
| `daily.time` format | `"YYYY-MM-DD"` strings — `pd.to_datetime` parses correctly | PASS |
| No API key required | Request succeeded without auth header | PASS |
| Rate limit safe | 36 req/day << 10,000/day free tier limit | PASS |
| Arrivals field | Not applicable — weather source | N/A |
| District centroids | All 36 canonical MH district names have centroid entries in `DISTRICT_CENTROIDS` | PASS |

**Full field inventory:**

| API response field | Internal column | Type | Nullable | Coercion |
|---|---|---|---|---|
| `daily.time[i]` | `date` | str YYYY-MM-DD | never | `pd.to_datetime(times)` |
| `daily.temperature_2m_max[i]` | `temp_max_c` | float | rare | none |
| `daily.temperature_2m_min[i]` | `temp_min_c` | float | rare | none |
| `daily.precipitation_sum[i]` | `rainfall_mm` | float or null | yes | `fillna(0.0)` |
| `daily.et0_fao_evapotranspiration[i]` | `et0_mm` | float | rare | none |
| `latitude` (top-level) | `lat` | float | never | none |
| `longitude` (top-level) | `lon` | float | never | none |
| loop variable | `district_raw` | str | never | canonical district name from `DISTRICT_CENTROIDS` key |
| `FetchResult.params["lgd_code"]` | `lgd_code` | int | never | from `LGD_CODES` dict |

**No deviations from assumed design.**

# AgMarkNet — OGD data.gov.in

**Tier:** 1
**Source:** [data.gov.in resource 9ef84268](https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070)
**Credentials:** `AGMARKNET_API_KEY` in `.env`

## API notes

- Pagination: `limit`/`offset` query params; page size 100; `total` field in envelope (sometimes unreliable — dual termination: `len(records) < limit OR offset >= total`)
- Date filter: `filters[arrival_date]` as `DD/MM/YYYY`; state filter: `filters[state]=Maharashtra`
- Prices arrive as integers (INR/quintal); coerce to float in `parse()`
- Extra field `grade` present in live response — include in rename map

## Raw field → internal column

| API field | Internal column |
|---|---|
| state | state_raw |
| district | district_raw |
| market | market_name |
| commodity | commodity_raw |
| variety | variety |
| grade | grade |
| arrival_date | date (datetime, dayfirst=True) |
| min_price | price_min (float) |
| max_price | price_max (float) |
| modal_price | price_modal (float) |

`unit_raw` hardcoded to `"quintal"` — AgMarkNet always reports INR/quintal.

## Known quarantine patterns

Crops with parenthetical OGD names (e.g. `Arhar(Tur/Red Gram)(Whole)`, `Ridgeguard(Tori)`) need explicit aliases in `src/normalize/tables.py → CROP_ALIASES`.

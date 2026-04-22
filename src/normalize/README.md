# src/normalize

Normalizers map raw field values from connector `parse()` output to canonical forms
defined in `tables.py`. Each normalizer is a single concern.

## Normalizers

| Module | Class / function | Input column(s) | Output column(s) | Runs in |
|---|---|---|---|---|
| `district.py` | `DistrictNormalizer` | `district_raw` | `district_canonical`, `district_match_score`, `district_match_method` | `normalize_all()` |
| `crop.py` | `CropNormalizer` | `commodity_raw` | `crop_canonical`, `crop_match_score`, `crop_match_method` | `normalize_all()` |
| `season.py` | `SeasonNormalizer` | `crop_canonical` + `date` | `season_canonical` | `normalize_all()` |
| `unit.py` | `UnitNormalizer` | `unit_raw` | `unit_canonical`, `unit_conversion_factor` | `normalize_all()` |
| `grade.py` | `normalize_grade()` | `grade` / `grade_raw` | `grade_canonical` | `PriceReconciler.reconcile()` only |

## Execution order in normalize_all()

`district` → `crop` → `season` → `unit`

Grade runs separately at reconcile-time, not in the connector pipeline.

## Grade is reconciler-time only

Grade normalization is intentionally excluded from `normalize_all()`. Reasons:

1. The two sources use different column names (`grade` vs `grade_raw`) — there is no
   single raw column to normalize at connector time.
2. Grade is only needed for the natural key in cross-source deduplication.
3. Adding `grade_canonical` to clean Parquet would require schema changes to both
   connectors and the validation layer — premature until grade normalization is stable.

## Adding a new normalizer

1. Add canonical values and aliases to `tables.py`
2. Create `{name}.py` with a normalizer class or function following the pattern in `unit.py`
3. Wire it into `pipeline.py` `normalize_all()` if it's a connector-time concern
4. Update this README

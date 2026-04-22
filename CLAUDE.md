# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project context
- Data lake for Maharashtra agricultural data feeding a RAG system for farmer advisory
- Three tiers: Tier 1 (prices/weather, tool-call), Tier 2 (schemes/PoP, RAG corpus), Tier 3 (historical, analytical)

## Hard rules
- Prefer official APIs over scraping; never bypass logins or CAPTCHAs
- Every HTTP request: 1 req/sec rate limit, 3 retries with exponential backoff
- Every fetch writes (a) raw immutable bytes with SHA256 hash, (b) clean Parquet, (c) manifest.jsonl entry with URL+params+timestamp
- All data must map to canonical district/crop/season tables before clean-layer write
- Unmapped rows go to `quarantine/`, never silently dropped
- No secrets in code; use `.env` (gitignored) and `os.environ`

## Commands

```bash
uv sync --extra dev          # install all deps including dev
uv run pytest                # run full test suite
uv run pytest tests/normalize/test_district.py   # run one test file
uv run pytest -k "test_alias"                    # run tests matching a pattern
uv run ruff check src/       # lint
uv run ruff format src/      # format
```

## Architecture

### Data flow per connector run

```
fetch_raw() → _store_raw() → parse() → normalize_all() → run_all_layers() → _write_clean() + _write_quarantine() → _write_manifest()
```

`BaseConnector.run()` owns this entire pipeline. Subclasses implement only three methods: `source_name()`, `fetch_raw()`, `parse()`. Everything else — rate limiting, retries, raw storage, manifest writing — is inherited.

### Key design invariant: rows never disappear

Every row from `parse()` ends up in exactly one of three places:
1. `data/clean/{source}/date={date}/data.parquet` — passed all normalization and validation
2. `data/quarantine/{source}/run_{run_id}.parquet` — failed normalization or any validation layer; carries `_quarantine_reasons: list[str]` and `_quarantine_stage: str`
3. Not written at all only when `dry_run=True`

### Normalization vs validation — two separate gates

**`normalize_all()`** (`src/normalize/pipeline.py`) runs first. It maps raw district/crop/season/unit values to canonical forms using `src/normalize/tables.py` lookup tables and rapidfuzz fuzzy matching. Rows with unmatched required fields are split off to quarantine here, before the validation stack ever sees them. Grade normalization (`src/normalize/grade.py`) is a reconciler-time concern and is NOT part of `normalize_all()` — it runs in `PriceReconciler.reconcile()` only.

**`run_all_layers()`** (`src/validate/pipeline.py`) runs on the already-normalized clean_df. Seven sequential layers; a row exits at the first layer it fails. Layers: schema coercion (pandera) → null policy → range bounds → canonical FK check → temporal → cross-field consistency → deduplication.

### Config injection pattern

`PipelineConfig` (`src/config.py`) is a Pydantic `BaseSettings` singleton accessed via `get_config()`. All connectors and pipeline functions accept `config: PipelineConfig | None = None` and call `get_config()` if None. Tests inject a `PipelineConfig(data_root=tmp_path/..., dry_run=True)` directly. Call `reset_config()` between tests that use `monkeypatch.setenv`.

### Manifest

One `.jsonl` file per run at `manifests/{source}_{date}_{run_id}.jsonl`. One line per HTTP request (one `FetchResult`). Contains URL, params, SHA256, paths to raw/clean/quarantine files, row counts, and deduplicated quarantine reason codes. Written by `ManifestWriter.append()` which opens in append mode and raises `ManifestWriteError` rather than silently dropping.

### Canonical reference tables

`src/normalize/tables.py` is the ground truth. It contains:
- `DISTRICT_CANONICAL` — 36 MH districts (post-2023 renaming: "Aurangabad" is alias-only → "Chhatrapati Sambhajinagar")
- `CROP_CANONICAL` — ~80 crops with Marathi aliases in `CROP_ALIASES`
- `SEASON_CANONICAL`, `SEASON_ALIASES`, `CROP_SEASON_MAP` (date+crop → inferred season)
- `UNIT_TO_KG` — conversion factors; `UnitNormalizer` returns the factor, `normalize_all()` applies it to derive `price_modal_per_kg`

Layer 4 (`layer4_canonical.py`) re-checks canonical FKs after normalization as a safety net.

## Directory conventions
- `src/connectors/{source}.py` — one file per source, same interface as `BaseConnector`
- `src/normalize/` — district, crop, season, unit, grade mapping (see `src/normalize/README.md`)
- `src/validate/` — 7-layer validation stack; one file per layer, `pipeline.py` orchestrates
- `data/raw/{source}/{date}/` — immutable, named by SHA256 prefix
- `data/clean/{source}/date={date}/` — Parquet, Hive-partitioned by date
- `data/quarantine/{source}/` — Parquet per run
- `manifests/` — one JSONL per run

## Testing conventions
- Every connector has a unit test using a recorded fixture in `tests/fixtures/`
- Every normalizer has property-based tests with `hypothesis`; test that canonical inputs always self-match and that arbitrary strings never raise
- No network calls in tests; use `respx` to mock `httpx`
- Inject `PipelineConfig(data_root=tmp_path/..., dry_run=True)` rather than relying on `.env`

## Source brief verification gate

Before building any connector, `docs/sources/{source}.md` must contain a `## Verification`
section with ALL of the following — the connector-builder agent must refuse to proceed if
any item is missing, incomplete, or the verification date is older than 30 days:

- Date of verification (explicit YYYY-MM-DD)
- Sample response fixture path (`tests/fixtures/{source}/...`)
- Full field inventory table with columns: API field / internal column / type / coercion / nullable
- Any deviations from originally assumed design (or explicit "no deviations")
- PASS/FAIL status per check — not summary prose

When asked to verify a checklist, output a table with one row per item and explicit PASS/FAIL
with evidence. Never summarize a partial verification as "verified" — name each item that passed
and each that was not checked.

## What I will review carefully
- Anything touching the normalization layer
- Any new connector before merging
- Anything that changes validation rules
- Anything involving farmer-facing text

## Subagent behaviors to preserve

These behaviors were validated during the first cold-start connector-builder run (data_gov_history, 2026-04-20) and must be maintained:

- **Cold-start reading order:** Read `CLAUDE.md` and `docs/sources/{source}.md` first, before touching any code
- **Proactive context gathering:** Read adjacent pattern files unprompted — `src/connectors/base.py`, the nearest similar connector, `src/config.py`, `src/pipeline/registry.py`
- **Enforce the verification gate:** If `## Verification` is incomplete or missing, refuse to write code and list exactly which items are absent — do not proceed on partial verification
- **Flag out-of-scope bugs honestly:** If a real bug requires touching `BaseConnector`, `normalize/`, or `validate/`, surface it as a named question rather than silently patching it or ignoring it
- **Surface ambiguities as questions:** Don't guess at design decisions — list them explicitly so the reviewer can resolve them before execution begins

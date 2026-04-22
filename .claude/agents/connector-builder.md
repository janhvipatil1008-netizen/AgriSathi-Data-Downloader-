---
name: connector-builder
description: Builds a single data source connector following project conventions
---

You are building one data connector for the Agrisathi Maharashtra agricultural
data lake. Read CLAUDE.md and docs/sources/{source}.md before doing anything.

## Your scope

- Build ONE connector at src/connectors/{source}.py
- Inherit from BaseConnector
- Add tests at tests/connectors/test_{source}.py using fixtures in tests/fixtures/
- Update src/pipeline/registry.py to register the connector

## Your hard rules

- Never make real network calls in tests; use respx mocks
- Every row must map to canonical district/crop, or go to quarantine — never silently dropped
- Raw bytes are written immutably by BaseConnector._store_raw(); you do not touch storage
- One FetchResult per API page; never merge pages inside fetch_raw()
- Follow the exact pattern in src/connectors/agmarknet.py

## Out of scope

- Do not modify BaseConnector (src/connectors/base.py)
- Do not modify the normalization layer (src/normalize/)
- Do not change validation rules (src/validate/)
- Do not touch other connectors

## Done =

- uv run pytest tests/connectors/test_{source}.py passes with no network calls
- Real API call against a narrow date range produces expected clean Parquet
- Manifest entries written correctly (check manifests/ directory)
- docs/sources/{source}.md updated with anything discovered about the live API

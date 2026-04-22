"""
Historical Mandi Prices — OGD data.gov.in bulk resource (Tier 3).

Fetches historical mandi price data for Maharashtra from the OGD platform
bulk resource (resource ID 35985678-0d79-46b4-9ed6-6f13308a1d24).
Covers 2010 to approximately 2 weeks ago (bulk dataset has ~2-week lag).

Prices are in INR/quintal. No arrivals/volume field exists in this resource.

API: https://api.data.gov.in/resource/35985678-0d79-46b4-9ed6-6f13308a1d24
Requires AGMARKNET_API_KEY in .env (same key as agmarknet live connector).

Field names in this resource are PascalCase (unlike the live connector which
uses lowercase snake_case). Price fields are strings pre-Dec 2025, integers
from Dec 2025 onwards — pd.to_numeric handles both transparently.
"""
from __future__ import annotations

import json
from datetime import date as date_type
from datetime import datetime, timedelta, timezone
from typing import ClassVar

import pandas as pd

from src.connectors.base import BaseConnector, FetchResult

_BASE_URL = "https://api.data.gov.in/resource/35985678-0d79-46b4-9ed6-6f13308a1d24"
_PAGE_SIZE = 100


class DataGovHistoryConnector(BaseConnector):
    TIER: ClassVar[int] = 3
    # TODO(multi-day-partition): all dates in a backfill run land in a single Parquet
    # partition keyed to run_date (not Arrival_Date) because BaseConnector._write_clean()
    # uses the run timestamp as the partition key. Query by the `date` column, not the
    # partition path. Fix when BaseConnector is refactored to support per-data-date
    # partitioning (relevant once more time-series connectors exist).
    DEDUP_KEY: ClassVar[list[str]] = [
        "date",
        "district_canonical",
        "market_name",
        "crop_canonical",
    ]

    def __init__(
        self,
        config=None,
        start_date: date_type = date_type(2010, 1, 1),
        end_date: date_type | None = None,
    ) -> None:
        super().__init__(config)
        self.start_date = start_date
        # Bulk resource has ~2-week lag; default end is 14 days ago
        self.end_date = end_date if end_date is not None else (
            date_type.today() - timedelta(days=14)
        )

    def source_name(self) -> str:
        return "data_gov_history"

    def fetch_raw(self) -> list[FetchResult]:
        results: list[FetchResult] = []

        current = self.start_date
        while current <= self.end_date:
            date_str = current.strftime("%d/%m/%Y")  # OGD expects DD/MM/YYYY
            offset = 0
            total: int | None = None

            while True:
                params = {
                    "api-key": self.config.agmarknet_api_key or "test-key",
                    "format": "json",
                    "filters[State]": "Maharashtra",
                    "filters[Arrival_Date]": date_str,
                    "limit": str(_PAGE_SIZE),
                    "offset": str(offset),
                }
                resp = self._http_get(_BASE_URL, params=params)
                body = resp.json()
                records = body.get("records", [])
                if total is None:
                    total = int(body.get("total", 0))

                # Strip API key from manifest params — never log credentials
                manifest_params = {k: v for k, v in params.items() if k != "api-key"}

                results.append(FetchResult(
                    url=str(resp.request.url),
                    params=manifest_params,
                    raw_bytes=resp.content,
                    content_type=resp.headers.get("content-type", "application/json"),
                    fetched_at=datetime.now(timezone.utc),
                    http_status=resp.status_code,
                    response_headers=dict(resp.headers),
                ))

                offset += len(records)

                # Dual termination: len<limit is the safe fallback when total is unreliable;
                # offset>=total avoids a known-empty extra request when total is accurate.
                if len(records) < _PAGE_SIZE or offset >= total:
                    break

            current += timedelta(days=1)

        return results

    def parse(self, fetch_result: FetchResult) -> pd.DataFrame:
        body = json.loads(fetch_result.raw_bytes)
        records = body.get("records", [])
        if not records:
            return pd.DataFrame()

        df = pd.DataFrame(records)

        # Historical resource uses PascalCase field names (unlike live agmarknet which
        # uses lowercase snake_case). Field inventory verified 2026-04-20.
        rename_map = {
            "State":          "state_raw",
            "District":       "district_raw",
            "Market":         "market_name",
            "Commodity":      "commodity_raw",
            "Variety":        "variety",
            "Grade":          "grade_raw",
            "Arrival_Date":   "date",
            "Min_Price":      "price_min",
            "Max_Price":      "price_max",
            "Modal_Price":    "price_modal",
            "Commodity_Code": "commodity_code",
        }
        df = df.rename(columns={k: v for k, v in rename_map.items() if k in df.columns})

        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"], dayfirst=True, errors="coerce")

        # Price fields are strings pre-Dec 2025, integers from Dec 2025 onwards.
        # pd.to_numeric handles both transparently — do not attempt a type branch.
        for price_col in ("price_min", "price_max", "price_modal"):
            if price_col in df.columns:
                df[price_col] = pd.to_numeric(df[price_col], errors="coerce").astype(float)

        # Commodity_Code: type cutoff is earlier than price fields (already int in Mar 2024).
        # Coerce to str in all cases — it is an opaque code, not used for arithmetic.
        if "commodity_code" in df.columns:
            df["commodity_code"] = df["commodity_code"].apply(str)

        # Grade: store as-is. "FAQ" = Fair Average Quality (OGD baseline pre-2024).
        # Do not treat "FAQ" as null — it is a valid grade value.

        df["unit_raw"] = "quintal"  # Historical resource always reports prices in INR/quintal
        df["_fetch_url"] = fetch_result.url
        df["_fetched_at"] = fetch_result.fetched_at

        return df

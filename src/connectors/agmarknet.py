"""
AgMarkNet mandi price connector — Tier 1.

Fetches daily mandi (wholesale market) arrival and price data for Maharashtra
from the OGD platform (data.gov.in). Prices are in INR/quintal.

API: https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070
Requires AGMARKNET_API_KEY in .env.
"""
from __future__ import annotations

import json
from datetime import date as date_type
from datetime import datetime, timezone
from typing import ClassVar

import pandas as pd

from src.connectors.base import BaseConnector, FetchResult

_BASE_URL = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
_PAGE_SIZE = 100


class AgMarkNetConnector(BaseConnector):
    TIER: ClassVar[int] = 1
    DEDUP_KEY: ClassVar[list[str]] = [
        "date",
        "district_canonical",
        "market_name",
        "crop_canonical",
        "variety",
    ]

    def __init__(self, config=None, target_date: date_type | None = None) -> None:
        super().__init__(config)
        self.target_date = target_date or date_type.today()

    def source_name(self) -> str:
        return "agmarknet"

    def fetch_raw(self) -> list[FetchResult]:
        results = []
        offset = 0
        date_str = self.target_date.strftime("%d/%m/%Y")  # OGD expects DD/MM/YYYY

        while True:
            params = {
                "api-key": self.config.agmarknet_api_key or "test-key",
                "format": "json",
                "filters[state]": "Maharashtra",
                "filters[arrival_date]": date_str,
                "limit": str(_PAGE_SIZE),
                "offset": str(offset),
            }
            resp = self._http_get(_BASE_URL, params=params)
            body = resp.json()
            records = body.get("records", [])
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

        return results

    def parse(self, fetch_result: FetchResult) -> pd.DataFrame:
        body = json.loads(fetch_result.raw_bytes)
        records = body.get("records", [])
        if not records:
            return pd.DataFrame()

        df = pd.DataFrame(records)

        # Real OGD API uses lowercase snake_case (confirmed from live call 2026-04-19)
        rename_map = {
            "state":        "state_raw",
            "district":     "district_raw",
            "market":       "market_name",
            "commodity":    "commodity_raw",
            "variety":      "variety",
            "grade":        "grade",
            "arrival_date": "date",
            "min_price":    "price_min",
            "max_price":    "price_max",
            "modal_price":  "price_modal",
        }
        df = df.rename(columns={k: v for k, v in rename_map.items() if k in df.columns})

        if "date" in df.columns:
            df["date"] = pd.to_datetime(df["date"], dayfirst=True, errors="coerce")

        for price_col in ("price_min", "price_max", "price_modal"):
            if price_col in df.columns:
                df[price_col] = pd.to_numeric(df[price_col], errors="coerce").astype(float)

        df["_fetch_url"] = fetch_result.url
        df["_fetched_at"] = fetch_result.fetched_at
        df["unit_raw"] = "quintal"  # AgMarkNet always reports prices in INR/quintal

        return df

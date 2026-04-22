"""Open-Meteo district weather connector — Tier 1."""
from __future__ import annotations

import json
from datetime import date as date_type, datetime, timezone
from typing import ClassVar

import pandas as pd

from src.connectors.base import BaseConnector, FetchResult
from src.normalize.tables import DISTRICT_CENTROIDS, LGD_CODES

_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
_DAILY_FIELDS = (
    "temperature_2m_max,temperature_2m_min,"
    "precipitation_sum,et0_fao_evapotranspiration"
)


class IMDWeatherConnector(BaseConnector):
    TIER: ClassVar[int] = 1
    DEDUP_KEY: ClassVar[list[str]] = ["date", "district_canonical"]

    def __init__(self, config=None, target_date: date_type | None = None) -> None:
        super().__init__(config)
        self.target_date = target_date or date_type.today()

    def source_name(self) -> str:
        return "imd_weather"

    def fetch_raw(self) -> list[FetchResult]:
        results = []
        date_str = self.target_date.isoformat()

        for district, (lat, lon) in DISTRICT_CENTROIDS.items():
            lgd_code = LGD_CODES[district]
            params = {
                "latitude": lat,
                "longitude": lon,
                "start_date": date_str,
                "end_date": date_str,
                "daily": _DAILY_FIELDS,
                "timezone": "Asia/Kolkata",
            }
            resp = self._http_get(_ARCHIVE_URL, params=params)
            results.append(FetchResult(
                url=str(resp.request.url),
                params={**params, "district": district, "lgd_code": lgd_code},
                raw_bytes=resp.content,
                content_type=resp.headers.get("content-type", "application/json"),
                fetched_at=datetime.now(timezone.utc),
                http_status=resp.status_code,
                response_headers=dict(resp.headers),
            ))

        return results

    def parse(self, fetch_result: FetchResult) -> pd.DataFrame:
        body = json.loads(fetch_result.raw_bytes)
        daily = body.get("daily", {})
        times = daily.get("time", [])
        if not times:
            return pd.DataFrame()

        df = pd.DataFrame({
            "date":        pd.to_datetime(times),
            "temp_max_c":  daily.get("temperature_2m_max"),
            "temp_min_c":  daily.get("temperature_2m_min"),
            "rainfall_mm": daily.get("precipitation_sum"),
            "et0_mm":      daily.get("et0_fao_evapotranspiration"),
            "lat":         body.get("latitude"),
            "lon":         body.get("longitude"),
        })

        # precipitation_sum is null on days with no rain data — coerce to 0.0
        df["rainfall_mm"] = df["rainfall_mm"].fillna(0.0)

        df["district_raw"] = fetch_result.params["district"]
        df["lgd_code"]     = fetch_result.params["lgd_code"]
        df["_fetch_url"]   = fetch_result.url
        df["_fetched_at"]  = fetch_result.fetched_at

        return df

"""
pandera DataFrameSchema definitions per source type.
Used by Layer 1 to validate structure and dtypes.
"""
from __future__ import annotations

import pandera.pandas as pa
from pandera.pandas import Column, DataFrameSchema

# Shared base columns present in every source after normalisation
_BASE_COLUMNS = {
    "district_canonical": Column(str, nullable=True),
    "crop_canonical": Column(str, nullable=True),
    "season_canonical": Column(str, nullable=True),
    "_fetched_at": Column(pa.DateTime, nullable=True, coerce=True),
}

AGMARKNET_SCHEMA = DataFrameSchema(
    columns={
        **_BASE_COLUMNS,
        "date": Column(pa.DateTime, nullable=False, coerce=True),
        "market_name": Column(str, nullable=True),
        "variety": Column(str, nullable=True),
        "price_min": Column(float, nullable=True, coerce=True),
        "price_max": Column(float, nullable=True, coerce=True),
        "price_modal": Column(float, nullable=False, coerce=True),
        "arrivals_tonnes": Column(float, nullable=True, coerce=True),
    },
    coerce=True,
    strict=False,   # allow extra columns (normaliser adds canonical cols)
)

IMD_WEATHER_SCHEMA = DataFrameSchema(
    columns={
        **_BASE_COLUMNS,
        "date": Column(pa.DateTime, nullable=False, coerce=True),
        "rainfall_mm": Column(float, nullable=True, coerce=True),
        "temperature_max_c": Column(float, nullable=True, coerce=True),
        "temperature_min_c": Column(float, nullable=True, coerce=True),
    },
    coerce=True,
    strict=False,
)

SOURCE_SCHEMAS: dict[str, DataFrameSchema] = {
    "agmarknet": AGMARKNET_SCHEMA,
    "imd_weather": IMD_WEATHER_SCHEMA,
}


def get_schema(source_name: str) -> DataFrameSchema | None:
    return SOURCE_SCHEMAS.get(source_name)

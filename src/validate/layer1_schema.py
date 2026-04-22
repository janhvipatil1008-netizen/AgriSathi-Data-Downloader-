"""Layer 1: Column presence and dtype enforcement via pandera."""
from __future__ import annotations

import pandas as pd
import pandera.pandas as pa

from src.validate.schemas import get_schema


def run(df: pd.DataFrame, source_name: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Returns (clean_df, quarantine_df).
    Rows that fail dtype coercion land in quarantine with reason 'schema_dtype_coercion_failed'.
    A missing required column raises SchemaError immediately (connector bug, not a data issue).
    """
    schema = get_schema(source_name)
    if schema is None:
        return df, pd.DataFrame()

    try:
        validated = schema.validate(df, lazy=True)
        return validated, pd.DataFrame()
    except pa.errors.SchemaErrors as exc:
        failure_cases = exc.failure_cases
        bad_indices = set(failure_cases["index"].dropna().astype(int).tolist())
        quarantine_df = df.loc[df.index.isin(bad_indices)].copy()
        quarantine_df["_quarantine_reasons"] = [["schema_dtype_coercion_failed"]] * len(quarantine_df)
        clean_df = df.loc[~df.index.isin(bad_indices)].copy()
        return clean_df, quarantine_df

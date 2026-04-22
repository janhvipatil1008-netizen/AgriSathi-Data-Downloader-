from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from src.config import PipelineConfig
from src.logging_setup import get_logger
from src.validate import layer1_schema
from src.validate import layer2_nulls
from src.validate import layer3_ranges
from src.validate import layer4_canonical
from src.validate import layer5_temporal
from src.validate import layer6_crossfield
from src.validate import layer7_duplicate

_logger = get_logger("validate.pipeline")


@dataclass
class ValidationResult:
    clean_df: pd.DataFrame
    quarantine_df: pd.DataFrame
    report: dict = field(default_factory=dict)
    passed: bool = True


def run_all_layers(
    df: pd.DataFrame,
    source_name: str,
    dedup_key: list[str],
    config: PipelineConfig,
    tier: int = 1,
    existing_clean_path: Path | None = None,
) -> ValidationResult:
    """
    Run all 7 validation layers sequentially.
    A row exits at the first layer it fails — classified by first failure.
    """
    if df.empty:
        return ValidationResult(
            clean_df=df,
            quarantine_df=pd.DataFrame(),
            passed=True,
        )

    all_quarantine: list[pd.DataFrame] = []
    report: dict[str, dict] = {}
    current = df.copy()

    layers = [
        ("layer1_schema", lambda d: layer1_schema.run(d, source_name)),
        ("layer2_nulls", lambda d: layer2_nulls.run(d, source_name)),
        ("layer3_ranges", lambda d: layer3_ranges.run(d, source_name)),
        ("layer4_canonical", lambda d: layer4_canonical.run(d, source_name)),
        ("layer5_temporal", lambda d: layer5_temporal.run(d, source_name, tier=tier)),
        ("layer6_crossfield", lambda d: layer6_crossfield.run(d, source_name)),
        (
            "layer7_duplicate",
            lambda d: layer7_duplicate.run(
                d, source_name, dedup_key, existing_clean_path
            ),
        ),
    ]

    for layer_name, layer_fn in layers:
        t0 = time.monotonic()
        rows_in = len(current)
        clean, quarantined = layer_fn(current)
        elapsed_ms = (time.monotonic() - t0) * 1000

        report[layer_name] = {
            "in": rows_in,
            "out": len(clean),
            "quarantined": len(quarantined),
            "elapsed_ms": round(elapsed_ms, 1),
        }

        if not quarantined.empty:
            quarantined["_quarantine_stage"] = layer_name
            _logger.info(
                f"validate.{layer_name}.quarantined",
                rows_quarantined=len(quarantined),
                layer=layer_name,
            )
            all_quarantine.append(quarantined)

        current = clean

    combined_quarantine = (
        pd.concat(all_quarantine, ignore_index=True)
        if all_quarantine
        else pd.DataFrame()
    )

    return ValidationResult(
        clean_df=current,
        quarantine_df=combined_quarantine,
        report=report,
        passed=not current.empty,
    )

from __future__ import annotations

from dataclasses import dataclass

from src.normalize.tables import UNIT_CANONICAL, UNIT_TO_KG


@dataclass
class UnitNormalizeResult:
    canonical_unit: str
    conversion_factor: float
    original_unit: str
    match_method: str   # "exact" | "unmatched"


class UnitNormalizer:
    def normalize(self, unit: str | None) -> UnitNormalizeResult:
        if unit is None or not str(unit).strip():
            return UnitNormalizeResult(UNIT_CANONICAL, 1.0, str(unit), "unmatched")

        key = str(unit).strip().lower()
        if key in UNIT_TO_KG:
            return UnitNormalizeResult(UNIT_CANONICAL, UNIT_TO_KG[key], str(unit), "exact")

        return UnitNormalizeResult(UNIT_CANONICAL, 1.0, str(unit), "unmatched")

    def normalize_series(self, series) -> list[UnitNormalizeResult]:
        return [self.normalize(v) for v in series]

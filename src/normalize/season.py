from __future__ import annotations

from datetime import date

from src.normalize.base import BaseNormalizer, NormalizeResult
from src.normalize.tables import CROP_SEASON_MAP, SEASON_ALIASES, SEASON_CANONICAL


class SeasonNormalizer(BaseNormalizer):
    def _build_maps(self) -> None:
        for canonical in SEASON_CANONICAL:
            self._exact_map[canonical.lower()] = canonical
        for alias, canonical in SEASON_ALIASES.items():
            self._alias_map[alias.lower()] = canonical
        self._choices = [c.lower() for c in SEASON_CANONICAL]

    def infer_from_date(self, dt: date | None, crop: str | None = None) -> NormalizeResult:
        """Infer season from date + crop. Returns 'unmatched' if date is None."""
        if dt is None:
            return NormalizeResult(None, "", 0.0, "unmatched")

        if crop:
            crop_key = str(crop).strip().lower()
            if crop_key in CROP_SEASON_MAP:
                canonical = CROP_SEASON_MAP[crop_key]
                return NormalizeResult(canonical, "", 1.0, "alias")

        month = dt.month
        if 6 <= month <= 10:
            return NormalizeResult("kharif", "", 0.9, "fuzzy")
        if month in (11, 12, 1, 2, 3):
            return NormalizeResult("rabi", "", 0.9, "fuzzy")
        return NormalizeResult("zaid", "", 0.9, "fuzzy")

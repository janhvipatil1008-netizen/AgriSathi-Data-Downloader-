from __future__ import annotations

from src.normalize.base import BaseNormalizer, NormalizeResult
from src.normalize.tables import CROP_ALIASES, CROP_CANONICAL


class CropNormalizer(BaseNormalizer):
    def _build_maps(self) -> None:
        for canonical in CROP_CANONICAL:
            self._exact_map[canonical.lower()] = canonical
        for alias, canonical in CROP_ALIASES.items():
            self._alias_map[alias.lower()] = canonical
        self._choices = [c.lower() for c in CROP_CANONICAL]

    def normalize_variety(self, crop: str | None, variety: str | None) -> NormalizeResult:
        """Normalise crop first; variety is informational and returned as-is."""
        crop_result = self.normalize(crop)
        if variety and crop_result.canonical_value:
            label = f"{crop_result.canonical_value} ({variety})"
            return NormalizeResult(label, str(variety), crop_result.match_score, crop_result.match_method)
        return crop_result

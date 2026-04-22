from __future__ import annotations

from src.normalize.base import BaseNormalizer, NormalizeResult
from src.normalize.tables import DISTRICT_ALIASES, DISTRICT_CANONICAL, TALUKA_TO_DISTRICT


class DistrictNormalizer(BaseNormalizer):
    def _build_maps(self) -> None:
        for canonical in DISTRICT_CANONICAL:
            self._exact_map[canonical.lower()] = canonical
        for alias, canonical in DISTRICT_ALIASES.items():
            self._alias_map[alias.lower()] = canonical
        self._choices = [c.lower() for c in DISTRICT_CANONICAL]

    def normalize_taluka(self, taluka: str | None) -> NormalizeResult:
        """Look up taluka → district, then fall through to district fuzzy match."""
        if taluka is None or not str(taluka).strip():
            return NormalizeResult(None, str(taluka), 0.0, "unmatched")
        key = str(taluka).strip().lower()
        if key in TALUKA_TO_DISTRICT:
            canonical = TALUKA_TO_DISTRICT[key]
            return NormalizeResult(canonical, str(taluka), 1.0, "alias")
        return self.normalize(taluka)

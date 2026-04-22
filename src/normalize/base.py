from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd
from rapidfuzz import process as rf_process


@dataclass
class NormalizeResult:
    canonical_value: str | None
    original_value: str
    match_score: float       # 0.0–1.0
    match_method: str        # "exact" | "alias" | "fuzzy" | "unmatched"


class BaseNormalizer(ABC):
    def __init__(self, threshold: float = 0.80) -> None:
        self.threshold = threshold
        self._exact_map: dict[str, str] = {}   # lower(original) → canonical
        self._alias_map: dict[str, str] = {}   # lower(alias) → canonical
        self._choices: list[str] = []           # canonical values for fuzzy search
        self._build_maps()

    @abstractmethod
    def _build_maps(self) -> None:
        """Populate _exact_map, _alias_map, and _choices."""

    def normalize(self, value: str | None) -> NormalizeResult:
        if value is None or (isinstance(value, str) and not value.strip()):
            return NormalizeResult(None, str(value), 0.0, "unmatched")

        key = str(value).strip().lower()

        if key in self._exact_map:
            return NormalizeResult(self._exact_map[key], str(value), 1.0, "exact")

        if key in self._alias_map:
            return NormalizeResult(self._alias_map[key], str(value), 1.0, "alias")

        if self._choices:
            match = rf_process.extractOne(key, self._choices)
            if match is not None:
                best_str, score, _ = match
                normalised_score = score / 100.0
                if normalised_score >= self.threshold:
                    # Find canonical from choices (choices already are canonical lowercase keys)
                    canonical = self._exact_map.get(best_str, best_str)
                    return NormalizeResult(canonical, str(value), normalised_score, "fuzzy")
                return NormalizeResult(None, str(value), normalised_score, "unmatched")

        return NormalizeResult(None, str(value), 0.0, "unmatched")

    def normalize_series(self, series: pd.Series) -> pd.DataFrame:
        results = [self.normalize(v) for v in series]
        return pd.DataFrame({
            "canonical": [r.canonical_value for r in results],
            "original": [r.original_value for r in results],
            "match_score": [r.match_score for r in results],
            "match_method": [r.match_method for r in results],
        })

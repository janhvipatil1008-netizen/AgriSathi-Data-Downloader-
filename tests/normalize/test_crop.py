from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.normalize.crop import CropNormalizer
from src.normalize.tables import CROP_CANONICAL


@pytest.fixture()
def normalizer() -> CropNormalizer:
    return CropNormalizer(threshold=0.80)


def test_exact_canonical(normalizer: CropNormalizer):
    for crop in list(CROP_CANONICAL)[:10]:
        result = normalizer.normalize(crop)
        assert result.canonical_value == crop


def test_alias_tur(normalizer: CropNormalizer):
    for alias in ("tur", "toor", "arhar", "red gram"):
        result = normalizer.normalize(alias)
        assert result.canonical_value == "pigeon pea", f"{alias!r} should map to pigeon pea"


def test_alias_onion_marathi(normalizer: CropNormalizer):
    result = normalizer.normalize("कांदा")
    assert result.canonical_value == "onion"


def test_none_returns_unmatched(normalizer: CropNormalizer):
    result = normalizer.normalize(None)
    assert result.canonical_value is None
    assert result.match_method == "unmatched"


@given(st.text(min_size=0, max_size=50))
@settings(max_examples=100)
def test_normalize_never_raises(text: str):
    norm = CropNormalizer(threshold=0.80)
    result = norm.normalize(text)
    assert result.match_method in ("exact", "alias", "fuzzy", "unmatched")
    assert 0.0 <= result.match_score <= 1.0


@given(st.sampled_from(sorted(CROP_CANONICAL)))
def test_canonical_values_always_match(crop: str):
    norm = CropNormalizer(threshold=0.80)
    result = norm.normalize(crop)
    assert result.canonical_value == crop

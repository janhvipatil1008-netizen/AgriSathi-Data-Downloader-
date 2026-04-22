from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.normalize.unit import UnitNormalizer


@pytest.fixture()
def normalizer() -> UnitNormalizer:
    return UnitNormalizer()


def test_quintal_factor(normalizer: UnitNormalizer):
    result = normalizer.normalize("quintal")
    assert result.canonical_unit == "kg"
    assert result.conversion_factor == 100.0
    assert result.match_method == "exact"


def test_tonne_factor(normalizer: UnitNormalizer):
    result = normalizer.normalize("tonne")
    assert result.conversion_factor == 1000.0


def test_kg_factor(normalizer: UnitNormalizer):
    result = normalizer.normalize("kg")
    assert result.conversion_factor == 1.0


def test_gram_factor(normalizer: UnitNormalizer):
    result = normalizer.normalize("gram")
    assert result.conversion_factor == 0.001


def test_unknown_unit_defaults_to_1(normalizer: UnitNormalizer):
    result = normalizer.normalize("sack")
    assert result.canonical_unit == "kg"
    assert result.conversion_factor == 1.0
    assert result.match_method == "unmatched"


def test_none_defaults_to_1(normalizer: UnitNormalizer):
    result = normalizer.normalize(None)
    assert result.conversion_factor == 1.0


@given(st.text(min_size=0, max_size=20))
@settings(max_examples=100)
def test_normalize_never_raises(text: str):
    norm = UnitNormalizer()
    result = norm.normalize(text)
    assert result.canonical_unit == "kg"
    assert result.conversion_factor > 0

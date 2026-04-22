from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.normalize.district import DistrictNormalizer
from src.normalize.tables import DISTRICT_CANONICAL, TALUKA_TO_DISTRICT


@pytest.fixture()
def normalizer() -> DistrictNormalizer:
    return DistrictNormalizer(threshold=0.80)


def test_exact_canonical_match(normalizer: DistrictNormalizer):
    for district in list(DISTRICT_CANONICAL)[:10]:
        result = normalizer.normalize(district)
        assert result.canonical_value == district
        assert result.match_method in ("exact", "alias")


def test_alias_aurangabad(normalizer: DistrictNormalizer):
    result = normalizer.normalize("Aurangabad")
    assert result.canonical_value == "Chhatrapati Sambhajinagar"
    assert result.match_method == "alias"


def test_alias_poona(normalizer: DistrictNormalizer):
    # "Poona" is not in DISTRICT_ALIASES — should fuzzy-match to "Pune"
    result = normalizer.normalize("Poona")
    assert result.canonical_value == "Pune"


def test_none_returns_unmatched(normalizer: DistrictNormalizer):
    result = normalizer.normalize(None)
    assert result.canonical_value is None
    assert result.match_method == "unmatched"


def test_empty_string_returns_unmatched(normalizer: DistrictNormalizer):
    result = normalizer.normalize("")
    assert result.canonical_value is None


def test_taluka_lookup(normalizer: DistrictNormalizer):
    result = normalizer.normalize_taluka("haveli")
    assert result.canonical_value == "Pune"
    assert result.match_method == "alias"


def test_unknown_taluka_falls_through(normalizer: DistrictNormalizer):
    result = normalizer.normalize_taluka("SomeFakeTaluka")
    # Should try fuzzy match — result may be unmatched or a low-confidence match
    assert isinstance(result.canonical_value, (str, type(None)))


@given(st.text(min_size=0, max_size=50))
@settings(max_examples=100)
def test_normalize_never_raises(text: str):
    norm = DistrictNormalizer(threshold=0.80)
    result = norm.normalize(text)
    assert result.match_method in ("exact", "alias", "fuzzy", "unmatched")
    assert 0.0 <= result.match_score <= 1.0


@given(st.sampled_from(sorted(DISTRICT_CANONICAL)))
def test_canonical_values_always_match(district: str):
    norm = DistrictNormalizer(threshold=0.80)
    result = norm.normalize(district)
    assert result.canonical_value == district

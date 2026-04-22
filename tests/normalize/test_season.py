from __future__ import annotations

from datetime import date

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.normalize.season import SeasonNormalizer
from src.normalize.tables import SEASON_CANONICAL


@pytest.fixture()
def normalizer() -> SeasonNormalizer:
    return SeasonNormalizer(threshold=0.80)


def test_exact_kharif(normalizer: SeasonNormalizer):
    assert normalizer.normalize("kharif").canonical_value == "kharif"


def test_alias_marathi(normalizer: SeasonNormalizer):
    assert normalizer.normalize("खरीफ").canonical_value == "kharif"
    assert normalizer.normalize("रब्बी").canonical_value == "rabi"


def test_numeric_alias(normalizer: SeasonNormalizer):
    assert normalizer.normalize("1").canonical_value == "kharif"
    assert normalizer.normalize("2").canonical_value == "rabi"


def test_infer_kharif_from_august(normalizer: SeasonNormalizer):
    result = normalizer.infer_from_date(date(2026, 8, 15))
    assert result.canonical_value == "kharif"


def test_infer_rabi_from_december(normalizer: SeasonNormalizer):
    result = normalizer.infer_from_date(date(2026, 12, 1))
    assert result.canonical_value == "rabi"


def test_infer_from_crop_overrides_date(normalizer: SeasonNormalizer):
    # wheat is always rabi regardless of date
    result = normalizer.infer_from_date(date(2026, 8, 15), crop="wheat")
    assert result.canonical_value == "rabi"


def test_infer_none_date_returns_unmatched(normalizer: SeasonNormalizer):
    result = normalizer.infer_from_date(None)
    assert result.canonical_value is None


@given(st.text(min_size=0, max_size=30))
@settings(max_examples=100)
def test_normalize_never_raises(text: str):
    norm = SeasonNormalizer(threshold=0.80)
    result = norm.normalize(text)
    assert result.match_method in ("exact", "alias", "fuzzy", "unmatched")

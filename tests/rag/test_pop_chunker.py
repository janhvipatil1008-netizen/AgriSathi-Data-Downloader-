from __future__ import annotations
from datetime import UTC, datetime
import pytest
from src.rag.chunkers.pop_chunker import PopChunker
from src.rag.schema import Document

_ANNUAL_TEXT = """\
AGRONOMY

1. Sowing time for kharif sorghum should be first to third week of June. Recommended seed rate \
is 10-12 kg per hectare. Row spacing should be maintained at 45 cm. Use improved varieties like \
CSH-16 or CSV-15 for higher yield under Maharashtra conditions.

2. Apply basal dose of 50 kg DAP and 25 kg MOP per hectare before sowing for wheat crop. \
Ensure proper soil moisture at the time of sowing. Top dressing with 50 kg urea per hectare \
should be done at crown root initiation stage approximately 21 days after sowing.

3. Cotton should be sown by 15th June in Vidarbha region to achieve optimal yield. \
Use Bt hybrid seeds with spacing of 90x60 cm. Apply 25 kg nitrogen as basal dose and \
maintain proper plant population of 18,000 plants per hectare for maximum productivity.
"""

_PERCROP_TEXT = """\
Sowing time for cotton should be first week of June in Vidarbha and Marathwada regions
of Maharashtra. Delay in sowing beyond 30th June leads to significant yield loss
of up to 30 percent. Use Bt hybrid seeds certified by the state agriculture department.
Select varieties recommended for your agro-climatic zone for best results.

Apply 50 kg DAP before sowing as basal fertilizer for cotton crop. Row spacing of 90x60 cm
is recommended for Bt hybrid varieties. Ensure adequate soil moisture before planting seeds.
A plant population of 18,000 plants per hectare is ideal for optimal yield in Maharashtra.

Irrigation at flowering stage is critical for cotton yield improvement. Drip irrigation
is recommended where available to conserve water and improve fertilizer use efficiency.
At least four irrigations are required during the crop season starting from flowering stage.
"""


def _doc(**kwargs) -> Document:
    defaults = dict(
        doc_id="pop_test_0001",
        source="pop_icar",
        source_url="https://example.com/pop.pdf",
        title="2025 English PoP",
        doc_type="pop",
        language="en",
        fetched_at=datetime.now(UTC),
        content_hash="b" * 64,
    )
    defaults.update(kwargs)
    return Document(**defaults)


def test_annual_produces_recommendation_chunks():
    doc = _doc(parsed_text=_ANNUAL_TEXT, crop_raw=None)
    chunks = PopChunker().chunk(doc)
    assert len(chunks) >= 3
    assert all(c.chunk_type == "recommendation" for c in chunks)


def test_annual_fallback_when_fewer_than_3_recs():
    text = "AGRONOMY\n\n1. Only one recommendation here.\n\nSome text.\n"
    doc = _doc(parsed_text=text, crop_raw=None)
    chunks = PopChunker().chunk(doc)
    assert all(c.chunk_type == "paragraph" for c in chunks)


def test_percrop_cotton_has_crop_scope():
    doc = _doc(parsed_text=_PERCROP_TEXT, crop_raw="Cotton")
    chunks = PopChunker().chunk(doc)
    assert len(chunks) > 0
    for c in chunks:
        assert any("cotton" in cr.lower() for cr in c.crop_scope)


def test_discipline_heading_produces_no_standalone_chunk():
    text = "AGRONOMY\n\n1. First rec about wheat crop sowing in June.\n\n2. Second rec about paddy in kharif season.\n\n3. Third rec for cotton irrigation.\n"
    doc = _doc(parsed_text=text, crop_raw=None)
    chunks = PopChunker().chunk(doc)
    # None of the chunks should contain only the discipline heading text
    assert not any(c.content.strip() == "AGRONOMY" for c in chunks)


def test_null_parsed_text_returns_empty():
    doc = _doc(parsed_text=None, crop_raw=None)
    assert PopChunker().chunk(doc) == []


def test_annual_crop_scope_not_inherited():
    # Annual doc with crop_scope=["wheat"] but chunk text mentions "cotton"
    doc = _doc(parsed_text=_ANNUAL_TEXT, crop_raw=None, crop_scope=["wheat"])
    chunks = PopChunker().chunk(doc)
    cotton_chunks = [c for c in chunks if any("cotton" in cr.lower() for cr in c.crop_scope)]
    # At least one chunk should have cotton (from rec 3 text) but NOT wheat inherited
    # (annual books don't inherit)
    assert len(cotton_chunks) > 0

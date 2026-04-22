from __future__ import annotations
from datetime import UTC, datetime
import html2text
import pytest
from pathlib import Path
from src.rag.chunkers.scheme_chunker import SchemeChunker
from src.rag.schema import Document

FIXTURE = Path("tests/fixtures/maha_schemes/sample_detail_state_agri_mech.html")


def _make_doc(**kwargs) -> Document:
    defaults = dict(
        doc_id="test_doc_0001",
        source="maha_schemes",
        source_url="https://example.com/scheme?str=abc",
        title="State Agriculture Mechanization Scheme",
        doc_type="scheme",
        language="en",
        fetched_at=datetime.now(UTC),
        content_hash="a" * 64,
    )
    defaults.update(kwargs)
    return Document(**defaults)


@pytest.fixture(scope="module")
def scheme_doc():
    html = FIXTURE.read_text(encoding="utf-8")
    parsed_text = html2text.html2text(html)
    return _make_doc(parsed_text=parsed_text)


@pytest.fixture(scope="module")
def scheme_chunks(scheme_doc):
    return SchemeChunker().chunk(scheme_doc)


def test_returns_chunks(scheme_chunks):
    assert 5 <= len(scheme_chunks) <= 25


def test_all_within_token_bounds(scheme_chunks):
    from src.rag.chunkers.base import _token_count
    for c in scheme_chunks:
        assert 50 <= c.token_count <= 2000


def test_breadcrumb_in_every_chunk(scheme_chunks, scheme_doc):
    for c in scheme_chunks:
        assert c.content.startswith(f"[{scheme_doc.title}")


def test_district_crop_scope_are_lists(scheme_chunks):
    for c in scheme_chunks:
        assert isinstance(c.district_scope, list)
        assert isinstance(c.crop_scope, list)


def test_linked_list_chain(scheme_chunks):
    assert scheme_chunks[0].prev_chunk_id is None
    assert scheme_chunks[-1].next_chunk_id is None
    for c in scheme_chunks[1:-1]:
        assert c.prev_chunk_id is not None
        assert c.next_chunk_id is not None


def test_chunk_id_format(scheme_chunks, scheme_doc):
    for i, c in enumerate(scheme_chunks):
        assert c.chunk_id == f"{scheme_doc.doc_id}_{i:04d}"


def test_empty_for_null_parsed_text():
    doc = _make_doc(parsed_text=None)
    assert SchemeChunker().chunk(doc) == []


def test_crop_scope_inherits_when_no_crops_in_chunk():
    doc = _make_doc(parsed_text="## Eligibility\nFarmer must own land.", crop_scope=["cotton"])
    chunks = SchemeChunker().chunk(doc)
    assert all("cotton" in c.crop_scope for c in chunks)

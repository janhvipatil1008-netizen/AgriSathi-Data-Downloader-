from __future__ import annotations
import json
import pytest
from src.rag.schema import ChunkVector
from datetime import UTC, datetime


def _cv(chunk_id: str, doc_id: str = "doc1") -> ChunkVector:
    return ChunkVector(
        chunk_id=chunk_id,
        embedding=[0.1] * 1024,
        embedding_model="test-model",
        doc_id=doc_id,
        district_scope=[],
        crop_scope=["cotton"],
        doc_type="scheme",
        language="en",
    )


def test_upsert_then_get(ephemeral_store):
    ephemeral_store.upsert_chunks([_cv("chunk_0001")])
    result = ephemeral_store.get_chunk("chunk_0001")
    assert result is not None
    assert result["doc_id"] == "doc1"


def test_delete_by_doc_id(ephemeral_store):
    ephemeral_store.upsert_chunks([_cv("c1", "docA"), _cv("c2", "docA"), _cv("c3", "docA")])
    ephemeral_store.delete_by_doc_id("docA")
    assert ephemeral_store.count() == 0


def test_upsert_idempotent(ephemeral_store):
    cv = _cv("chunk_dup")
    ephemeral_store.upsert_chunks([cv])
    ephemeral_store.upsert_chunks([cv])
    assert ephemeral_store.count() == 1


def test_count_matches_upsert(ephemeral_store):
    cvs = [_cv(f"chunk_{i:04d}") for i in range(5)]
    ephemeral_store.upsert_chunks(cvs)
    assert ephemeral_store.count() == 5

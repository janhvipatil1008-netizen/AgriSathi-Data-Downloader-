from __future__ import annotations
import pytest
from src.rag.embedder import Embedder
from src.rag.schema import Chunk
from datetime import UTC, datetime


def _chunk(i: int) -> Chunk:
    return Chunk(
        chunk_id=f"doc_{i:04d}",
        doc_id="doc",
        chunk_index=i,
        content=f"Chunk content number {i} about cotton sowing in kharif season.",
        chunk_type="section",
        token_count=10,
        language="en",
        created_at=datetime.now(UTC),
    )


def test_returns_correct_length(tmp_path, mock_embedder):
    cfg_mock = type("C", (), {"rag_root": tmp_path})()
    from src.config import PipelineConfig
    cfg = PipelineConfig(data_root=tmp_path / "data")
    emb = Embedder(config=cfg)
    chunks = [_chunk(i) for i in range(5)]
    result = emb.embed_chunks(chunks)
    assert len(result) == 5
    assert all(len(e) == 1024 for e in result)


def test_cache_hit_skips_encode(tmp_path, mock_embedder, monkeypatch):
    from src.config import PipelineConfig
    cfg = PipelineConfig(data_root=tmp_path / "data")
    call_count = 0
    original = Embedder._encode_batch
    def counting_encode(self, texts):
        nonlocal call_count
        call_count += len(texts)
        return original(self, texts)
    monkeypatch.setattr(Embedder, "_encode_batch", counting_encode)
    emb = Embedder(config=cfg)
    chunks = [_chunk(i) for i in range(3)]
    emb.embed_chunks(chunks)
    first_count = call_count
    emb.embed_chunks(chunks)
    assert call_count == first_count  # no new calls


def test_different_model_causes_cache_miss(tmp_path, mock_embedder, monkeypatch):
    from src.config import PipelineConfig
    cfg = PipelineConfig(data_root=tmp_path / "data")
    call_counts = {"n": 0}
    def counting_encode(self, texts):
        call_counts["n"] += len(texts)
        return [[0.1] * 1024 for _ in texts]
    monkeypatch.setattr(Embedder, "_encode_batch", counting_encode)
    chunks = [_chunk(0)]
    emb1 = Embedder(config=cfg, model_name="model-a")
    emb1.embed_chunks(chunks)
    before = call_counts["n"]
    emb2 = Embedder(config=cfg, model_name="model-b")
    emb2.embed_chunks(chunks)
    assert call_counts["n"] > before


def test_batch_size_respected(tmp_path, monkeypatch):
    from src.config import PipelineConfig
    cfg = PipelineConfig(data_root=tmp_path / "data")
    batch_calls = []
    def counting_encode(self, texts):
        batch_calls.append(len(texts))
        return [[0.1] * 1024 for _ in texts]
    monkeypatch.setattr(Embedder, "_encode_batch", counting_encode)
    emb = Embedder(config=cfg, batch_size=32)
    chunks = [_chunk(i) for i in range(100)]
    emb.embed_chunks(chunks)
    import math
    assert len(batch_calls) == math.ceil(100 / 32)

from __future__ import annotations
import numpy as np
import pytest
import chromadb
from src.config import PipelineConfig
from src.rag.vector_store import VectorStore


@pytest.fixture
def tmp_config(tmp_path):
    return PipelineConfig(data_root=tmp_path / "data")


@pytest.fixture
def ephemeral_store(tmp_config):
    client = chromadb.EphemeralClient()
    # EphemeralClient instances share in-process state; delete collection if it exists
    try:
        client.delete_collection(VectorStore.COLLECTION_NAME)
    except Exception:
        pass
    return VectorStore(config=tmp_config, client=client)


@pytest.fixture
def mock_embedder(monkeypatch):
    def fake_encode_batch(self, texts):
        return (np.ones((len(texts), 1024), dtype="float32") * 0.1).tolist()
    monkeypatch.setattr("src.rag.embedder.Embedder._encode_batch", fake_encode_batch)

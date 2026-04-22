from __future__ import annotations
import hashlib
import json
import sqlite3
from pathlib import Path

import numpy as np

from src.config import PipelineConfig
from src.rag.schema import Chunk

_DDL = """
CREATE TABLE IF NOT EXISTS embedding_cache (
    content_hash TEXT NOT NULL,
    model        TEXT NOT NULL,
    embedding    BLOB NOT NULL,
    created_at   TEXT NOT NULL,
    PRIMARY KEY (content_hash, model)
)
"""


class Embedder:
    def __init__(self, config: PipelineConfig, model_name: str = "BAAI/bge-m3", batch_size: int = 32):
        self._model_name = model_name
        self._batch_size = batch_size
        self._cache_path = config.rag_root / "embedding_cache.db"
        self._cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._model = None
        with self._conn() as conn:
            conn.execute(_DDL)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._cache_path)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def embed_chunks(self, chunks: list[Chunk]) -> list[list[float]]:
        hashes = [hashlib.sha256(c.content.encode()).hexdigest() for c in chunks]
        cache = self._cache_lookup(hashes)
        miss_indices = [i for i, h in enumerate(hashes) if h not in cache]
        miss_texts = [chunks[i].content for i in miss_indices]

        new_embeddings: list[list[float]] = []
        for start in range(0, len(miss_texts), self._batch_size):
            batch = miss_texts[start:start + self._batch_size]
            new_embeddings.extend(self._encode_batch(batch))

        with self._conn() as conn:
            from datetime import UTC, datetime
            now = datetime.now(UTC).isoformat()
            for idx, emb in zip(miss_indices, new_embeddings):
                blob = np.array(emb, dtype="float32").tobytes()
                conn.execute(
                    "INSERT OR REPLACE INTO embedding_cache VALUES (?, ?, ?, ?)",
                    (hashes[idx], self._model_name, blob, now),
                )

        result: list[list[float]] = []
        for i, h in enumerate(hashes):
            if h in cache:
                result.append(cache[h])
            else:
                miss_pos = miss_indices.index(i)
                result.append(new_embeddings[miss_pos])
        return result

    def _cache_lookup(self, hashes: list[str]) -> dict[str, list[float]]:
        if not hashes:
            return {}
        placeholders = ",".join("?" * len(hashes))
        with self._conn() as conn:
            rows = conn.execute(
                f"SELECT content_hash, embedding FROM embedding_cache WHERE model=? AND content_hash IN ({placeholders})",
                [self._model_name, *hashes],
            ).fetchall()
        return {row[0]: np.frombuffer(row[1], dtype="float32").tolist() for row in rows}

    def _encode_batch(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self._model_name)
        return self._model.encode(texts, batch_size=self._batch_size, show_progress_bar=False).tolist()

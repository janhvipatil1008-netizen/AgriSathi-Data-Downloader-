from __future__ import annotations
import json
from src.config import PipelineConfig
from src.rag.schema import ChunkVector


class VectorStore:
    COLLECTION_NAME = "agrisathi_chunks"

    def __init__(self, config: PipelineConfig, client=None):
        import chromadb
        self._client = client or chromadb.PersistentClient(
            path=str(config.rag_root / "chroma")
        )
        self._collection = self._client.get_or_create_collection(
            name=self.COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert_chunks(self, chunk_vectors: list[ChunkVector]) -> None:
        if not chunk_vectors:
            return
        ids = [cv.chunk_id for cv in chunk_vectors]
        embeddings = [cv.embedding for cv in chunk_vectors]
        metadatas = [
            {
                "doc_id": cv.doc_id,
                "doc_type": cv.doc_type,
                "district_scope": json.dumps(cv.district_scope),
                "crop_scope": json.dumps(cv.crop_scope),
                "language": cv.language,
                "valid_from": cv.valid_from.isoformat() if cv.valid_from else "",
                "valid_until": cv.valid_until.isoformat() if cv.valid_until else "",
                "embedding_model": cv.embedding_model,
            }
            for cv in chunk_vectors
        ]
        self._collection.upsert(ids=ids, embeddings=embeddings, metadatas=metadatas)

    def delete_by_doc_id(self, doc_id: str) -> None:
        self._collection.delete(where={"doc_id": doc_id})

    def get_chunk(self, chunk_id: str) -> dict | None:
        result = self._collection.get(ids=[chunk_id], include=["metadatas"])
        if not result["ids"]:
            return None
        return result["metadatas"][0]

    def count(self) -> int:
        return self._collection.count()

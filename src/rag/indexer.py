from __future__ import annotations
import json
import structlog
import pandas as pd
from pathlib import Path
from src.config import PipelineConfig, get_config
from src.rag.schema import Document
from src.rag.chunkers.scheme_chunker import SchemeChunker
from src.rag.chunkers.pop_chunker import PopChunker
from src.rag.embedder import Embedder
from src.rag.vector_store import VectorStore
from src.rag.schema import ChunkVector
from datetime import UTC, datetime

_log = structlog.get_logger()

_CHUNKERS = {
    "maha_schemes": SchemeChunker,
    "pop_icar": PopChunker,
}


def _coerce_list_field(value, field_name: str, doc_id: str) -> list[str]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        _log.warning("indexer.list_field_as_string", field=field_name, doc_id=doc_id)
        try:
            result = json.loads(value)
            if isinstance(result, list):
                return result
        except (json.JSONDecodeError, ValueError):
            pass
        _log.error("indexer.unparseable_list_field", field=field_name, doc_id=doc_id)
        raise ValueError(f"Cannot parse list field {field_name} for doc {doc_id}")
    return []


def _load_documents(source: str, config: PipelineConfig) -> list[Document]:
    path = config.clean_root / "rag_documents" / f"source={source}" / "data.parquet"
    if not path.exists():
        _log.warning("indexer.parquet_not_found", path=str(path))
        return []
    df = pd.read_parquet(path, engine="pyarrow")
    docs = []
    for _, row in df.iterrows():
        row_dict = row.to_dict()
        doc_id = row_dict.get("doc_id", "unknown")
        try:
            for field in ("district_scope", "crop_scope", "season_scope"):
                row_dict[field] = _coerce_list_field(row_dict.get(field, []), field, doc_id)
            docs.append(Document(**{k: v for k, v in row_dict.items() if k in Document.model_fields}))
        except Exception as exc:
            _log.error("indexer.doc_skipped", doc_id=doc_id, error=str(exc))
    return docs


def _get_indexed_hashes(store: VectorStore) -> dict[str, str]:
    """Returns {doc_id: content_hash} for all docs already in the store."""
    try:
        result = store._collection.get(include=["metadatas"])
        hashes: dict[str, str] = {}
        for meta in result.get("metadatas") or []:
            if meta and "doc_id" in meta:
                # content_hash is not stored in vector store — treat all docs as needing index on first run
                pass
        return hashes
    except Exception:
        return {}


def index_sources(
    sources: list[str],
    config: PipelineConfig,
    vector_store: VectorStore,
    embedder: Embedder,
    dry_run: bool = False,
) -> dict[str, int]:
    results: dict[str, int] = {}
    for source in sources:
        if source not in _CHUNKERS:
            raise ValueError(f"Unknown source: {source}. Known: {list(_CHUNKERS)}")
        chunker = _CHUNKERS[source]()
        docs = _load_documents(source, config)
        _log.info("indexer.source_loaded", source=source, doc_count=len(docs))
        total_chunks = 0
        for doc in docs:
            chunks = chunker.chunk(doc)
            if not chunks:
                _log.warning("indexer.no_chunks", doc_id=doc.doc_id)
                continue
            if not dry_run:
                vector_store.delete_by_doc_id(doc.doc_id)
                embeddings = embedder.embed_chunks(chunks)
                chunk_vectors = [
                    ChunkVector(
                        chunk_id=c.chunk_id,
                        embedding=emb,
                        embedding_model=embedder._model_name,
                        doc_id=c.doc_id,
                        district_scope=c.district_scope,
                        crop_scope=c.crop_scope,
                        doc_type=doc.doc_type,
                        valid_from=c.valid_from,
                        valid_until=c.valid_until,
                        language=c.language,
                    )
                    for c, emb in zip(chunks, embeddings)
                ]
                vector_store.upsert_chunks(chunk_vectors)
            total_chunks += len(chunks)
        results[source] = total_chunks
        _log.info("indexer.source_done", source=source, chunks=total_chunks)
    return results


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Index Tier 2 documents into vector store")
    parser.add_argument("--sources", nargs="+", default=list(_CHUNKERS))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    cfg = get_config()
    store = VectorStore(config=cfg)
    emb = Embedder(config=cfg)
    counts = index_sources(args.sources, cfg, store, emb, dry_run=args.dry_run)
    for src, n in counts.items():
        print(f"{src}: {n} chunks")

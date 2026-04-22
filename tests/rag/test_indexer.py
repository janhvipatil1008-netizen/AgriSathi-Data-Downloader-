from __future__ import annotations
import json
import pytest
import pandas as pd
import chromadb
from pathlib import Path
from datetime import UTC, datetime
from src.config import PipelineConfig
from src.rag.vector_store import VectorStore
from src.rag.embedder import Embedder
from src.rag.indexer import index_sources


def _write_scheme_parquet(path: Path, n_docs: int = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for i in range(n_docs):
        rows.append({
            "doc_id": f"scheme_{i:04d}",
            "source": "maha_schemes",
            "source_url": f"https://example.com/scheme?str=hash{i}",
            "title": f"Test Scheme {i}",
            "doc_type": "scheme",
            "language": "en",
            "crop_raw": None,
            "published_date": None,
            "fetched_at": datetime.now(UTC),
            "raw_file_path": None,
            "parsed_text": (
                "## Eligibility\n"
                "The scheme is open to all small and marginal farmers who own or lease agricultural land "
                "in Maharashtra. The farmer must be a resident of Maharashtra and have a valid Aadhaar card "
                "linked to their bank account. Women farmers and SC/ST farmers are given priority.\n\n"
                "## Coverage\n"
                "The scheme covers all 36 districts of Maharashtra including Pune, Nashik, Nagpur, Amravati, "
                "Aurangabad, and Konkan divisions. Subsidy is provided for purchase of tractors, power tillers, "
                "threshers, and other farm mechanization equipment under this program.\n\n"
                "## Application Process\n"
                "Eligible farmers can apply online at the MahaDBT portal (mahadbt.maharashtra.gov.in). "
                "Applications are accepted from June to August each year. The district agriculture officer "
                "will verify the application and approve the subsidy within 30 working days of submission.\n\n"
                "## Required Documents\n"
                "Applicants must submit Aadhaar card, bank passbook copy, land ownership certificate or "
                "lease agreement, caste certificate if applicable, and a recent passport-size photograph. "
                "All documents must be self-attested before submission to the district agriculture office."
            ),
            "district_scope": [],
            "crop_scope": [],
            "season_scope": [],
            "valid_from": None,
            "valid_until": None,
            "content_hash": f"hash_{i}" * 8,
        })
    pd.DataFrame(rows).to_parquet(path, index=False)


@pytest.fixture
def setup(tmp_path, mock_embedder):
    cfg = PipelineConfig(data_root=tmp_path / "data")
    store = VectorStore(config=cfg, client=chromadb.EphemeralClient())
    emb = Embedder(config=cfg)
    parquet_path = cfg.clean_root / "rag_documents" / "source=maha_schemes" / "data.parquet"
    _write_scheme_parquet(parquet_path, n_docs=2)
    return cfg, store, emb, parquet_path


def test_index_produces_chunks(setup):
    cfg, store, emb, _ = setup
    counts = index_sources(["maha_schemes"], cfg, store, emb)
    assert counts["maha_schemes"] > 0
    assert store.count() > 0


def test_idempotent(setup):
    cfg, store, emb, _ = setup
    index_sources(["maha_schemes"], cfg, store, emb)
    count_after_first = store.count()
    index_sources(["maha_schemes"], cfg, store, emb)
    assert store.count() == count_after_first


def test_unknown_source_raises(setup):
    cfg, store, emb, _ = setup
    with pytest.raises(ValueError, match="Unknown source"):
        index_sources(["nonexistent"], cfg, store, emb)

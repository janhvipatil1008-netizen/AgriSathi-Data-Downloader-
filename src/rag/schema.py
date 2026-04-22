from __future__ import annotations
from datetime import date, datetime
from pydantic import BaseModel


class Document(BaseModel):
    doc_id: str
    source: str
    source_url: str
    title: str
    doc_type: str
    language: str
    crop_raw: str | None = None
    published_date: date | None = None
    fetched_at: datetime
    raw_file_path: str | None = None
    parsed_text: str | None = None
    district_scope: list[str] = []
    crop_scope: list[str] = []
    season_scope: list[str] = []
    valid_from: date | None = None
    valid_until: date | None = None
    content_hash: str


class Chunk(BaseModel):
    chunk_id: str          # f"{doc_id}_{chunk_index:04d}"
    doc_id: str
    chunk_index: int
    content: str
    section_path: list[str] = []
    heading: str = ""
    chunk_type: str        # "section" | "recommendation" | "paragraph"
    district_scope: list[str] = []
    crop_scope: list[str] = []
    season_scope: list[str] = []
    valid_from: date | None = None
    valid_until: date | None = None
    token_count: int
    language: str
    prev_chunk_id: str | None = None
    next_chunk_id: str | None = None
    created_at: datetime


class ChunkVector(BaseModel):
    chunk_id: str
    embedding: list[float]
    embedding_model: str
    doc_id: str
    district_scope: list[str] = []
    crop_scope: list[str] = []
    doc_type: str
    valid_from: date | None = None
    valid_until: date | None = None
    language: str

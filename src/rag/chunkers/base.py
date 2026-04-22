from __future__ import annotations
import re
from abc import ABC, abstractmethod
from datetime import UTC, datetime

import tiktoken

from src.rag.schema import Chunk, Document
from src.normalize.tables import CROP_CANONICAL, CROP_ALIASES, DISTRICT_CANONICAL, DISTRICT_ALIASES, SEASON_CANONICAL

_ENCODER = tiktoken.get_encoding("cl100k_base")


def _token_count(text: str) -> int:
    return len(_ENCODER.encode(text))


class Chunker(ABC):
    @abstractmethod
    def chunk(self, document: Document) -> list[Chunk]: ...

    def _token_count(self, text: str) -> int:
        return _token_count(text)

    def _split_at_ceiling(self, text: str, ceiling: int = 1500) -> list[str]:
        """Split text into pieces each <= ceiling tokens, preferring paragraph breaks."""
        if _token_count(text) <= ceiling:
            return [text]
        parts = []
        remaining = text
        while _token_count(remaining) > ceiling:
            # Find last \n\n before ceiling
            tokens = _ENCODER.encode(remaining)
            # Decode first `ceiling` tokens to get a safe character offset
            safe_text = _ENCODER.decode(tokens[:ceiling])
            break_pos = safe_text.rfind("\n\n")
            if break_pos == -1:
                # Hard split at safe_text boundary
                parts.append(safe_text)
                remaining = remaining[len(safe_text):]
            else:
                parts.append(safe_text[:break_pos])
                remaining = remaining[len(safe_text[:break_pos]):].lstrip("\n")
        if remaining.strip():
            parts.append(remaining)
        return parts

    def _find_districts(self, text: str) -> list[str]:
        lower = text.lower()
        found = set()
        for d in DISTRICT_CANONICAL:
            if d.lower() in lower:
                found.add(d)
        for alias, canonical in DISTRICT_ALIASES.items():
            if alias.lower() in lower:
                found.add(canonical)
        return sorted(found)

    def _find_crops(self, text: str) -> list[str]:
        lower = text.lower()
        found = set()
        for c in CROP_CANONICAL:
            if c.lower() in lower:
                found.add(c)
        for alias, canonical in CROP_ALIASES.items():
            if alias.lower() in lower:
                found.add(canonical)
        return sorted(found)

    def _find_seasons(self, text: str) -> list[str]:
        lower = text.lower()
        return sorted(s for s in SEASON_CANONICAL if s.lower() in lower)

    def _link_chunks(self, chunks: list[Chunk]) -> list[Chunk]:
        for i, chunk in enumerate(chunks):
            chunk.prev_chunk_id = chunks[i - 1].chunk_id if i > 0 else None
            chunk.next_chunk_id = chunks[i + 1].chunk_id if i < len(chunks) - 1 else None
        return chunks

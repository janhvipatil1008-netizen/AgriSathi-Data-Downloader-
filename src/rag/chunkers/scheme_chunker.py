from __future__ import annotations
import re
from datetime import UTC, datetime
from src.rag.chunkers.base import Chunker, _token_count
from src.rag.schema import Chunk, Document

_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+)", re.MULTILINE)
_FLOOR = 50
_SOFT_CEIL = 1500
_HARD_CEIL = 2000


class SchemeChunker(Chunker):
    def chunk(self, document: Document) -> list[Chunk]:
        if not document.parsed_text:
            return []
        return self._link_chunks(self._build_chunks(document))

    def _build_chunks(self, document: Document) -> list[Chunk]:
        chunks: list[Chunk] = []
        section_path: list[str] = []
        buffer_lines: list[str] = []
        current_heading = ""

        def flush(path: list[str], heading: str) -> None:
            text = "\n".join(buffer_lines).strip()
            if not text or _token_count(text) < _FLOOR:
                return
            for piece in self._split_at_ceiling(text, _SOFT_CEIL):
                piece = piece.strip()
                if not piece or _token_count(piece) < _FLOOR:
                    continue
                breadcrumb = f"[{document.title} > {' > '.join(path)}]" if path else f"[{document.title}]"
                content = f"{breadcrumb}\n{piece}"
                idx = len(chunks)
                districts = self._find_districts(piece) or list(document.district_scope)
                crops = self._find_crops(piece) or list(document.crop_scope)
                seasons = self._find_seasons(piece) or list(document.season_scope)
                chunks.append(Chunk(
                    chunk_id=f"{document.doc_id}_{idx:04d}",
                    doc_id=document.doc_id,
                    chunk_index=idx,
                    content=content,
                    section_path=list(path),
                    heading=heading,
                    chunk_type="section",
                    district_scope=districts,
                    crop_scope=crops,
                    season_scope=seasons,
                    valid_from=document.valid_from,
                    valid_until=document.valid_until,
                    token_count=_token_count(content),
                    language=document.language,
                    created_at=datetime.now(UTC),
                ))

        for line in document.parsed_text.splitlines():
            m = _HEADING_RE.match(line)
            if m:
                flush(section_path, current_heading)
                buffer_lines.clear()
                level = len(m.group(1))
                title = m.group(2).strip()
                section_path = section_path[:level - 1] + [title]
                current_heading = title
            else:
                buffer_lines.append(line)

        flush(section_path, current_heading)
        return chunks

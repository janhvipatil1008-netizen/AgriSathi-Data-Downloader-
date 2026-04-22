from __future__ import annotations
import re
from datetime import UTC, datetime
from src.rag.chunkers.base import Chunker, _token_count
from src.rag.schema import Chunk, Document

_REC_RE = re.compile(r"^(\d{1,3})\.\s+[A-Z\u0900-\u097F]")
_DISCIPLINE_RE = re.compile(
    r"^(AGRONOMY|SOIL SCIENCE|PLANT PROTECTION|PLANT PATHOLOGY|ENTOMOLOGY|IRRIGATION|POST.HARVEST|AGRICULTURAL ENGINEERING)\s*$",
    re.IGNORECASE,
)
_FLOOR = 50
_SOFT_CEIL = 1500

import structlog
_log = structlog.get_logger()


class PopChunker(Chunker):
    def chunk(self, document: Document) -> list[Chunk]:
        if not document.parsed_text:
            return []
        if document.crop_raw is None:
            return self._link_chunks(self._chunk_annual(document))
        return self._link_chunks(self._chunk_percrop(document))

    def _chunk_annual(self, document: Document) -> list[Chunk]:
        lines = document.parsed_text.splitlines()
        boundaries = [i for i, ln in enumerate(lines) if _REC_RE.match(ln.strip())]
        if len(boundaries) < 3:
            _log.warning("pop_chunker.fallback_to_paragraph", doc_id=document.doc_id, boundaries_found=len(boundaries))
            return self._chunk_percrop(document)

        chunks: list[Chunk] = []
        # Group lines between numbered boundaries
        boundary_set = set(boundaries)
        segments: list[tuple[str, str, list[str]]] = []  # (rec_line, text, section_path)
        current_rec = ""
        current_disc = ""
        buf: list[str] = []

        for i, line in enumerate(lines):
            stripped = line.strip()
            disc_m = _DISCIPLINE_RE.match(stripped)
            if disc_m:
                current_disc = stripped.title()
                continue
            if i in boundary_set:
                if current_rec and buf:
                    segments.append((current_rec, "\n".join(buf).strip(), [current_disc, current_rec] if current_disc else [current_rec]))
                    buf = []
                current_rec = stripped
                buf = [line]  # include the recommendation line itself
            else:
                if current_rec:
                    buf.append(line)

        if current_rec and buf:
            segments.append((current_rec, "\n".join(buf).strip(), [current_disc, current_rec] if current_disc else [current_rec]))

        for rec_line, text, path in segments:
            for piece in self._split_at_ceiling(text, _SOFT_CEIL):
                piece = piece.strip()
                if not piece or _token_count(piece) < _FLOOR:
                    continue
                breadcrumb = f"[{document.title} > {' > '.join(path)}]"
                content = f"{breadcrumb}\n{piece}"
                idx = len(chunks)
                chunks.append(Chunk(
                    chunk_id=f"{document.doc_id}_{idx:04d}",
                    doc_id=document.doc_id,
                    chunk_index=idx,
                    content=content,
                    section_path=path,
                    heading=rec_line,
                    chunk_type="recommendation",
                    district_scope=self._find_districts(piece),
                    crop_scope=self._find_crops(piece),  # NOT inherited
                    season_scope=self._find_seasons(piece),
                    valid_from=document.valid_from,
                    valid_until=document.valid_until,
                    token_count=_token_count(content),
                    language=document.language,
                    created_at=datetime.now(UTC),
                ))
        return chunks

    def _chunk_percrop(self, document: Document) -> list[Chunk]:
        paragraphs = [p.strip() for p in document.parsed_text.split("\n\n") if p.strip()]
        chunks: list[Chunk] = []
        for para in paragraphs:
            for piece in self._split_at_ceiling(para, _SOFT_CEIL):
                piece = piece.strip()
                if not piece or _token_count(piece) < _FLOOR:
                    continue
                base_crops = [document.crop_raw] if document.crop_raw else []
                found_crops = self._find_crops(piece)
                crop_scope = sorted(set(base_crops) | set(found_crops))
                idx = len(chunks)
                path = ["Per-crop PoP", document.crop_raw or ""]
                breadcrumb = f"[{document.title} > {' > '.join(p for p in path if p)}]"
                content = f"{breadcrumb}\n{piece}"
                chunks.append(Chunk(
                    chunk_id=f"{document.doc_id}_{idx:04d}",
                    doc_id=document.doc_id,
                    chunk_index=idx,
                    content=content,
                    section_path=path,
                    heading="",
                    chunk_type="paragraph",
                    district_scope=self._find_districts(piece),
                    crop_scope=crop_scope,
                    season_scope=self._find_seasons(piece),
                    valid_from=document.valid_from,
                    valid_until=document.valid_until,
                    token_count=_token_count(content),
                    language=document.language,
                    created_at=datetime.now(UTC),
                ))
        return chunks

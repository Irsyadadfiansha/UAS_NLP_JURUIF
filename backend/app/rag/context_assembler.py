from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.config import get_settings
from app.rag.chunker import estimate_tokens
from app.rag.retriever import RetrievedChunk


@dataclass
class AssembledContext:
    formatted_context: str
    selected_chunks: list[RetrievedChunk]
    selected_by_code: dict[str, RetrievedChunk]
    total_tokens: int


def _normalize_for_dedupe(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def assemble_context(
    retrieved_chunks: list[RetrievedChunk],
    max_context_tokens: int | None = None,
) -> AssembledContext:
    """
    Deduplicates identical/near-identical chunks, enforces token budget,
    and labels every chunk with its immutable database `chunk_code`.
    """
    settings = get_settings()
    budget = max_context_tokens if max_context_tokens is not None else settings.max_context_tokens

    seen_hashes: set[str] = set()
    selected: list[RetrievedChunk] = []
    blocks: list[str] = []
    used_tokens = 0

    for chunk in retrieved_chunks:
        norm = _normalize_for_dedupe(chunk.content)
        if not norm or norm in seen_hashes:
            continue

        page_label = (
            f"Halaman {chunk.page_start}"
            if chunk.page_start == chunk.page_end
            else f"Halaman {chunk.page_start}-{chunk.page_end}"
        )
        section_part = f" | Bagian: {chunk.section_title}" if chunk.section_title else ""
        block = (
            f"[CHUNK_ID: {chunk.chunk_code} | Dokumen: {chunk.document_title} | {page_label}{section_part}]\n"
            f"{chunk.content}"
        )
        block_tokens = estimate_tokens(block)

        if selected and used_tokens + block_tokens > budget:
            continue

        seen_hashes.add(norm)
        selected.append(chunk)
        blocks.append(block)
        used_tokens += block_tokens

    formatted = "\n\n---\n\n".join(blocks)
    by_code = {c.chunk_code: c for c in selected}
    return AssembledContext(
        formatted_context=formatted,
        selected_chunks=selected,
        selected_by_code=by_code,
        total_tokens=used_tokens,
    )

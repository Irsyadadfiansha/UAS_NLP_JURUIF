from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.config import get_settings

# Indonesian academic document structure patterns (BAB, Bagian, Pasal, Lampiran, numbered subheadings)
_HEADING_PATTERNS = [
    re.compile(r"^(?:BAB|BAGIAN)\s+(?:[IVXLCDM]+|\d+|KESATU|KEDUA|KETIGA|KEEMPAT|KELIMA|KEENAM|KETUJUH|KEDELAPAN)(?:\b.*)?$", re.IGNORECASE),
    re.compile(r"^PASAL\s+\d+(?:\s+[A-Z])?(?:\b.*)?$", re.IGNORECASE),
    re.compile(r"^LAMPIRAN\s*(?:[IVXLCDM]+|\d+|[A-Z])?(?:\b.*)?$", re.IGNORECASE),
    re.compile(r"^\d+(?:\.\d+){1,3}\.?\s+[A-ZÀ-Ÿ][^\n]{2,110}$"),
    re.compile(r"^[A-Z]\.\s+[A-ZÀ-Ÿ][^\n]{2,110}$"),
]

_TABLE_SEP_RE = re.compile(r"^\|(?:\s*:?-{3,}:?\s*\|)+\s*$")


@dataclass
class ChunkDraft:
    chunk_index: int
    section_title: str | None
    page_start: int
    page_end: int
    content: str
    token_count: int
    is_table: bool = False
    is_ocr: bool = False


@dataclass
class _Block:
    text: str
    page_number: int
    is_ocr: bool
    is_heading: bool = False
    is_table: bool = False
    section_title: str | None = None


def estimate_tokens(text: str) -> int:
    """Fast, deterministic token count estimator aligned with subword tokenizers for Indonesian/English."""
    if not text:
        return 0
    # Split words and punctuation; Indonesian words average ~1.3 subword tokens
    words = re.findall(r"\w+|[^\w\s]", text)
    return max(1, int(round(len(words) * 1.15)))


def is_structural_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped or len(stripped) > 140 or stripped.startswith("|"):
        return False
    # Never treat Table-of-Contents dot-leader lines (e.g., "2.4 Dosen Penguji ...... 13") as headings
    if re.search(r"\.{4,}\s*\d+\s*$", stripped):
        return False
    # Avoid treating full sentences ending with period as headings unless BAB/PASAL
    for idx, pattern in enumerate(_HEADING_PATTERNS):
        if pattern.match(stripped):
            if idx >= 3 and stripped.endswith("."):
                return False
            return True
    return False


def _parse_page_into_blocks(
    cleaned_text: str,
    page_number: int,
    is_ocr: bool,
    current_section: str | None,
) -> tuple[list[_Block], str | None]:
    blocks: list[_Block] = []
    if not cleaned_text.strip():
        return blocks, current_section

    lines = cleaned_text.splitlines()
    i = 0
    para_lines: list[str] = []

    def flush_paragraph():
        nonlocal para_lines
        if para_lines:
            text = "\n".join(para_lines).strip()
            if text:
                blocks.append(
                    _Block(
                        text=text,
                        page_number=page_number,
                        is_ocr=is_ocr,
                        section_title=current_section,
                    )
                )
            para_lines = []

    while i < len(lines):
        line = lines[i].strip()

        # Blank line terminates current paragraph
        if not line:
            flush_paragraph()
            i += 1
            continue

        # Detect Markdown table block: line starts/ends with '|' and next line is separator
        if (
            line.startswith("|")
            and line.endswith("|")
            and i + 1 < len(lines)
            and _TABLE_SEP_RE.match(lines[i + 1].strip())
        ):
            flush_paragraph()
            table_lines = [line, lines[i + 1].strip()]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|") and lines[i].strip().endswith("|"):
                table_lines.append(lines[i].strip())
                i += 1
            blocks.append(
                _Block(
                    text="\n".join(table_lines),
                    page_number=page_number,
                    is_ocr=is_ocr,
                    is_table=True,
                    section_title=current_section,
                )
            )
            continue

        # Detect structural heading (BAB / Pasal / Subbab)
        if is_structural_heading(line):
            flush_paragraph()
            heading_text = line
            # If BAB I is followed by an uppercase title line, combine them into one heading
            if (
                re.match(r"^(?:BAB|BAGIAN)\s+(?:[IVXLCDM]+|\d+)$", line, re.IGNORECASE)
                and i + 1 < len(lines)
                and lines[i + 1].strip()
                and len(lines[i + 1].strip()) <= 100
                and not is_structural_heading(lines[i + 1].strip())
                and not lines[i + 1].strip().startswith("|")
            ):
                next_line = lines[i + 1].strip()
                if next_line.isupper() or next_line.istitle():
                    heading_text = f"{line} — {next_line}"
                    i += 1
            current_section = heading_text[:250]
            blocks.append(
                _Block(
                    text=heading_text,
                    page_number=page_number,
                    is_ocr=is_ocr,
                    is_heading=True,
                    section_title=current_section,
                )
            )
            i += 1
            continue

        para_lines.append(line)
        i += 1

    flush_paragraph()
    return blocks, current_section


def _split_large_table(block: _Block, max_tokens: int) -> list[_Block]:
    """Splits a table that exceeds max_tokens while ALWAYS keeping header + separator on every piece."""
    lines = block.text.splitlines()
    if len(lines) <= 3 or estimate_tokens(block.text) <= max_tokens:
        return [block]

    header = lines[0]
    sep = lines[1]
    header_block = f"{header}\n{sep}"
    header_tokens = estimate_tokens(header_block)

    pieces: list[_Block] = []
    current_rows: list[str] = []
    current_tokens = header_tokens

    for row in lines[2:]:
        row_tokens = estimate_tokens(row)
        if current_rows and current_tokens + row_tokens > max_tokens:
            pieces.append(
                _Block(
                    text="\n".join([header_block, *current_rows]),
                    page_number=block.page_number,
                    is_ocr=block.is_ocr,
                    is_table=True,
                    section_title=block.section_title,
                )
            )
            current_rows = [row]
            current_tokens = header_tokens + row_tokens
        else:
            current_rows.append(row)
            current_tokens += row_tokens

    if current_rows:
        pieces.append(
            _Block(
                text="\n".join([header_block, *current_rows]),
                page_number=block.page_number,
                is_ocr=block.is_ocr,
                is_table=True,
                section_title=block.section_title,
            )
        )
    return pieces


def _split_long_paragraph(block: _Block, max_tokens: int, overlap_tokens: int) -> list[_Block]:
    if estimate_tokens(block.text) <= max_tokens:
        return [block]

    # Split by sentences first, falling back to words
    sentences = re.split(r"(?<=[.!?])\s+", block.text)
    if len(sentences) == 1:
        words = block.text.split()
        units = [" ".join(words[i : i + 40]) for i in range(0, len(words), 40)]
    else:
        units = sentences

    pieces: list[_Block] = []
    buf: list[str] = []
    buf_tokens = 0
    for unit in units:
        u_tokens = estimate_tokens(unit)
        if buf and buf_tokens + u_tokens > max_tokens:
            pieces.append(
                _Block(
                    text=" ".join(buf).strip(),
                    page_number=block.page_number,
                    is_ocr=block.is_ocr,
                    section_title=block.section_title,
                )
            )
            # Keep overlap from tail of buf
            overlap_buf: list[str] = []
            ov_tokens = 0
            for prev in reversed(buf):
                pt = estimate_tokens(prev)
                if ov_tokens + pt > overlap_tokens and overlap_buf:
                    break
                overlap_buf.insert(0, prev)
                ov_tokens += pt
            buf = overlap_buf + [unit]
            buf_tokens = sum(estimate_tokens(x) for x in buf)
        else:
            buf.append(unit)
            buf_tokens += u_tokens

    if buf:
        pieces.append(
            _Block(
                text=" ".join(buf).strip(),
                page_number=block.page_number,
                is_ocr=block.is_ocr,
                section_title=block.section_title,
            )
        )
    return pieces


def _tail_overlap_text(text: str, overlap_tokens: int) -> str:
    if overlap_tokens <= 0 or not text.strip():
        return ""
    words = text.split()
    approx_words = max(1, int(overlap_tokens / 1.15))
    if len(words) <= approx_words:
        return text.strip()
    return " ".join(words[-approx_words:]).strip()


def chunk_pages(
    cleaned_pages: list[tuple[int, str, bool]],
    chunk_size_tokens: int | None = None,
    chunk_overlap_tokens: int | None = None,
) -> list[ChunkDraft]:
    """
    Chunks cleaned document pages into structure-aware and table-aware chunks.
    Input items: (page_number, cleaned_text, is_ocr).
    """
    settings = get_settings()
    max_tokens = chunk_size_tokens if chunk_size_tokens is not None else settings.chunk_size_tokens
    overlap_tokens = (
        chunk_overlap_tokens if chunk_overlap_tokens is not None else settings.chunk_overlap_tokens
    )

    all_blocks: list[_Block] = []
    current_section: str | None = None
    for page_num, text, is_ocr in cleaned_pages:
        page_blocks, current_section = _parse_page_into_blocks(text, page_num, is_ocr, current_section)
        for blk in page_blocks:
            if blk.is_table:
                all_blocks.extend(_split_large_table(blk, max_tokens))
            elif not blk.is_heading:
                all_blocks.extend(_split_long_paragraph(blk, max_tokens, overlap_tokens))
            else:
                all_blocks.append(blk)

    chunks: list[ChunkDraft] = []
    buf: list[_Block] = []
    buf_tokens = 0

    def emit_buffer() -> str:
        nonlocal buf, buf_tokens
        if not buf:
            return ""
        content = "\n\n".join(b.text for b in buf).strip()
        if not content:
            buf = []
            buf_tokens = 0
            return ""
        # Pick the primary section title (prefer first non-None section in buffer)
        sec = next((b.section_title for b in buf if b.section_title), None)
        page_start = min(b.page_number for b in buf)
        page_end = max(b.page_number for b in buf)
        has_table = any(b.is_table for b in buf)
        has_ocr = any(b.is_ocr for b in buf)

        chunks.append(
            ChunkDraft(
                chunk_index=len(chunks),
                section_title=sec,
                page_start=page_start,
                page_end=page_end,
                content=content,
                token_count=estimate_tokens(content),
                is_table=has_table,
                is_ocr=has_ocr,
            )
        )
        buf = []
        buf_tokens = 0
        return content

    for blk in all_blocks:
        blk_tokens = estimate_tokens(blk.text)

        # New major heading starts a fresh chunk (avoid mixing unrelated BAB/Pasal when buffer is meaningful)
        if blk.is_heading and buf and buf_tokens >= max(80, max_tokens // 5):
            emit_buffer()

        # Tables are kept intact with their headers: if adding table overflows, emit buffer first
        if blk.is_table and buf and buf_tokens + blk_tokens > max_tokens:
            emit_buffer()

        # Standard token budget check
        if buf and buf_tokens + blk_tokens > max_tokens:
            prev_section = buf[-1].section_title
            prev_page = buf[-1].page_number
            prev_ocr = buf[-1].is_ocr
            prev_was_table = buf[-1].is_table
            emitted_text = emit_buffer()

            # Carry overlap within the same section (skip overlap if previous block was a table or current is table/heading)
            if (
                overlap_tokens > 0
                and not prev_was_table
                and not blk.is_table
                and not blk.is_heading
                and blk.section_title == prev_section
            ):
                ov_text = _tail_overlap_text(emitted_text, overlap_tokens)
                if ov_text and estimate_tokens(ov_text) + blk_tokens <= max_tokens:
                    ov_block = _Block(
                        text=ov_text,
                        page_number=prev_page,
                        is_ocr=prev_ocr,
                        section_title=prev_section,
                    )
                    buf.append(ov_block)
                    buf_tokens += estimate_tokens(ov_text)

        buf.append(blk)
        buf_tokens += blk_tokens

        # If a standalone table fills or exceeds the chunk budget, emit immediately
        if blk.is_table and buf_tokens >= int(max_tokens * 0.85):
            emit_buffer()

    emit_buffer()
    return chunks

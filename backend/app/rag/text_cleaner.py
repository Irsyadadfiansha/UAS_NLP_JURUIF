from __future__ import annotations

import re
from collections import Counter

from app.rag.pdf_extractor import ExtractedPage

# Matches standalone page numbers like "12", "- 12 -", "Halaman 12", "Hal. 12", "12 / 40", "iv"
_PAGE_NUMBER_LINE_RE = re.compile(
    r"^\s*(?:[-–—]?\s*(?:halaman|hal\.?|page)?\s*\d{1,4}(?:\s*(?:/|dari|of)\s*\d{1,4})?\s*[-–—]?|"
    r"[-–—]?\s*[ivxlcdm]{1,6}\s*[-–—]?)\s*$",
    re.IGNORECASE,
)

# Fixes line-break hyphenation between lowercase letters without altering Indonesian compound words on same line
_HYPHEN_BREAK_RE = re.compile(r"([a-zà-ÿ])-\n([a-zà-ÿ])")


def _normalize_edge_line(line: str) -> str:
    collapsed = re.sub(r"\s+", " ", line.strip()).lower()
    # Replace standalone numbers so running headers with page numbers still match
    return re.sub(r"\b\d+\b", "#", collapsed)


def detect_repeated_headers_footers(pages: list[ExtractedPage]) -> set[str]:
    """Detects lines repeating in the top 2 or bottom 2 lines across >= 40% of pages (min 3 pages)."""
    non_empty_pages = [p for p in pages if p.raw_text.strip()]
    if len(non_empty_pages) < 3:
        return set()

    counts: Counter[str] = Counter()
    for page in non_empty_pages:
        lines = [ln.strip() for ln in page.raw_text.splitlines() if ln.strip()]
        if not lines:
            continue
        candidates = set()
        for ln in lines[:2] + lines[-2:]:
            if ln.startswith("|") and ln.endswith("|"):
                continue
            norm = _normalize_edge_line(ln)
            if 3 <= len(norm) <= 140:
                candidates.add(norm)
        for c in candidates:
            counts[c] += 1

    threshold = max(3, int(len(non_empty_pages) * 0.4 + 0.999))
    return {norm for norm, cnt in counts.items() if cnt >= threshold}


def clean_page_text(raw_text: str, repeated_edges: set[str] | None = None) -> str:
    """
    Cleans repeated headers/footers, standalone page numbers, hyphenation across line breaks,
    and redundant whitespace while preserving numbers, article/clause numbering, and Markdown tables.
    """
    if not raw_text:
        return ""

    repeated = repeated_edges or set()
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    lines = normalized.split("\n")

    filtered: list[str] = []
    non_empty_indices = [i for i, ln in enumerate(lines) if ln.strip()]
    edge_indices = set(non_empty_indices[:2] + non_empty_indices[-2:])

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            filtered.append("")
            continue
        # Keep markdown table rows untouched
        if stripped.startswith("|") and stripped.endswith("|"):
            filtered.append(stripped)
            continue
        if idx in edge_indices:
            if _PAGE_NUMBER_LINE_RE.match(stripped):
                continue
            if _normalize_edge_line(stripped) in repeated:
                continue
        elif _PAGE_NUMBER_LINE_RE.match(stripped) and len(stripped) <= 18:
            # Also drop isolated page numbers that appear after OCR artifacts
            continue
        # Collapse excessive horizontal spaces without changing numbers or symbols
        cleaned_line = re.sub(r"[ \t]{2,}", " ", stripped)
        filtered.append(cleaned_line)

    joined = "\n".join(filtered)
    # Rejoin end-of-line hyphenation
    joined = _HYPHEN_BREAK_RE.sub(r"\1\2", joined)
    # Collapse 3+ consecutive newlines to paragraph break (\n\n)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def clean_document_pages(pages: list[ExtractedPage]) -> list[tuple[ExtractedPage, str]]:
    repeated = detect_repeated_headers_footers(pages)
    return [(page, clean_page_text(page.raw_text, repeated)) for page in pages]

from __future__ import annotations

import hashlib
import io
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pymupdf as fitz

from app.core.config import get_settings

logger = logging.getLogger(__name__)

PDF_MAGIC_PREFIX = b"%PDF-"


@dataclass
class ExtractedPage:
    page_number: int
    raw_text: str
    is_ocr: bool = False
    tables_markdown: list[str] = field(default_factory=list)
    ocr_warning: str | None = None


def compute_sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def validate_pdf_bytes(filename: str, content: bytes, max_bytes: int | None = None) -> None:
    settings = get_settings()
    limit = max_bytes if max_bytes is not None else settings.max_upload_bytes
    if not filename or not filename.lower().endswith(".pdf"):
        raise ValueError("File harus berformat PDF (.pdf).")
    if len(content) == 0:
        raise ValueError("File PDF kosong.")
    if len(content) > limit:
        max_mb = limit // (1024 * 1024)
        raise ValueError(f"Ukuran file melebihi batas maksimum {max_mb} MB.")
    if not content[:1024].lstrip().startswith(PDF_MAGIC_PREFIX):
        raise ValueError("Konten file tidak valid sebagai dokumen PDF.")


def _format_table_as_markdown(rows: list[list[str | None]]) -> str:
    cleaned_rows: list[list[str]] = []
    for row in rows:
        cleaned = [
            " ".join((cell or "").replace("\r", " ").replace("\n", " ").split()).replace("|", "\\|")
            for cell in row
        ]
        if any(cleaned):
            cleaned_rows.append(cleaned)
    if len(cleaned_rows) < 2:
        return ""
    col_count = max(len(r) for r in cleaned_rows)
    padded = [r + [""] * (col_count - len(r)) for r in cleaned_rows]
    header = "| " + " | ".join(padded[0]) + " |"
    sep = "| " + " | ".join(["---"] * col_count) + " |"
    body = ["| " + " | ".join(r) + " |" for r in padded[1:]]
    return "\n".join([header, sep, *body])


def _extract_page_tables(page: fitz.Page) -> tuple[list[str], list[fitz.Rect]]:
    tables_md: list[str] = []
    rects: list[fitz.Rect] = []
    try:
        finder = page.find_tables()
        if finder and getattr(finder, "tables", None):
            for tbl in finder.tables:
                extracted = tbl.extract()
                if extracted:
                    md = _format_table_as_markdown(extracted)
                    if md:
                        tables_md.append(md)
                        if tbl.bbox:
                            rects.append(fitz.Rect(tbl.bbox))
    except Exception as exc:
        logger.debug("Table extraction skipped on page %d: %s", page.number + 1, exc)
    return tables_md, rects


def _extract_text_excluding_rects(page: fitz.Page, table_rects: list[fitz.Rect]) -> str:
    if not table_rects:
        return page.get_text("text") or ""

    blocks = page.get_text("blocks") or []
    kept_blocks: list[tuple[float, float, str]] = []
    for block in blocks:
        # block tuple: (x0, y0, x1, y1, text, block_no, block_type)
        if len(block) < 7 or block[6] != 0:
            continue
        b_rect = fitz.Rect(block[0], block[1], block[2], block[3])
        overlaps_table = any(
            (b_rect & t_rect).get_area() > 0.5 * max(b_rect.get_area(), 1.0)
            for t_rect in table_rects
        )
        if not overlaps_table:
            text = (block[4] or "").strip()
            if text:
                kept_blocks.append((block[1], block[0], text))

    kept_blocks.sort(key=lambda item: (item[0], item[1]))
    return "\n\n".join(item[2] for item in kept_blocks)


def _run_tesseract_ocr(page: fitz.Page, lang: str) -> tuple[str, str | None]:
    try:
        import pytesseract
        from PIL import Image

        pix = page.get_pixmap(matrix=fitz.Matrix(200 / 72, 200 / 72), alpha=False)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        text = pytesseract.image_to_string(img, lang=lang)
        return text or "", None
    except Exception as exc:
        warning = f"OCR gagal dijalankan pada halaman {page.number + 1}: {exc}"
        logger.warning(warning)
        return "", warning


def extract_pdf_pages(
    pdf_path: Path,
    ocr_min_chars: int | None = None,
    tesseract_lang: str | None = None,
    ocr_fn: Callable[[fitz.Page, str], tuple[str, str | None]] | None = None,
) -> list[ExtractedPage]:
    settings = get_settings()
    min_chars = ocr_min_chars if ocr_min_chars is not None else settings.ocr_min_chars_threshold
    lang = tesseract_lang or settings.tesseract_lang
    ocr_runner = ocr_fn or _run_tesseract_ocr

    pages: list[ExtractedPage] = []
    with fitz.open(str(pdf_path)) as doc:
        for idx in range(len(doc)):
            page = doc[idx]
            page_num = idx + 1
            tables_md, table_rects = _extract_page_tables(page)
            non_table_text = _extract_text_excluding_rects(page, table_rects).strip()

            combined_parts: list[str] = []
            if non_table_text:
                combined_parts.append(non_table_text)
            if tables_md:
                combined_parts.extend(tables_md)
            raw_text = "\n\n".join(combined_parts).strip()

            is_ocr = False
            ocr_warning: str | None = None
            if len(raw_text) < min_chars:
                ocr_text, ocr_warning = ocr_runner(page, lang)
                is_ocr = True
                if ocr_text.strip():
                    raw_text = ocr_text.strip()

            pages.append(
                ExtractedPage(
                    page_number=page_num,
                    raw_text=raw_text,
                    is_ocr=is_ocr,
                    tables_markdown=tables_md,
                    ocr_warning=ocr_warning,
                )
            )

    return pages

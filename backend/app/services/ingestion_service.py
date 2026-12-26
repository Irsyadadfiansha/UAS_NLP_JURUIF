from __future__ import annotations

import logging
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import Chunk, Document, DocumentPage, IngestionJob
from app.rag.chunker import chunk_pages
from app.rag.embeddings import EmbeddingProvider, get_embedding_provider
from app.rag.pdf_extractor import (
    compute_sha256_bytes,
    compute_sha256_file,
    extract_pdf_pages,
    validate_pdf_bytes,
)
from app.rag.text_cleaner import clean_document_pages

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="juruif-ingest")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _derive_title_from_filename(filename: str) -> str:
    stem = Path(filename).stem
    cleaned = stem.replace("_", " ").replace("-", " ")
    return " ".join(cleaned.split()).strip() or "Dokumen Akademik"


def ensure_storage_dirs() -> tuple[Path, Path]:
    settings = get_settings()
    docs_dir = Path(settings.documents_dir)
    uploads_dir = Path(settings.uploads_dir)
    docs_dir.mkdir(parents=True, exist_ok=True)
    uploads_dir.mkdir(parents=True, exist_ok=True)
    return docs_dir, uploads_dir


def register_uploaded_pdf(
    db: Session,
    original_filename: str,
    content: bytes,
    title: str | None = None,
    uploaded_by: str | None = None,
) -> tuple[Document, IngestionJob]:
    """Validates PDF, prevents duplicates via SHA-256, stores under safe UUID path, queues job."""
    validate_pdf_bytes(original_filename, content)
    sha256 = compute_sha256_bytes(content)

    existing = db.scalar(select(Document).where(Document.sha256_hash == sha256))
    if existing is not None:
        raise FileExistsError(
            f"Dokumen duplikat terdeteksi (SHA-256 sama dengan '{existing.title}')."
        )

    _, uploads_dir = ensure_storage_dirs()
    safe_filename = f"{uuid.uuid4().hex}.pdf"
    storage_path = uploads_dir / safe_filename
    storage_path.write_bytes(content)

    doc_title = (title or "").strip() or _derive_title_from_filename(original_filename)
    doc = Document(
        title=doc_title[:255],
        original_filename=Path(original_filename).name[:255],
        storage_path=str(storage_path),
        sha256_hash=sha256,
        file_size_bytes=len(content),
        mime_type="application/pdf",
        status="queued",
        is_active=True,
        active_version=0,
        uploaded_by=uploaded_by,
    )
    db.add(doc)
    db.flush()

    job = IngestionJob(
        document_id=doc.id,
        job_type="ingest",
        status="queued",
        target_version=1,
    )
    db.add(job)
    db.commit()
    db.refresh(doc)
    db.refresh(job)
    return doc, job


def queue_reindex_job(db: Session, doc: Document) -> IngestionJob:
    """Queues an atomic re-index job; existing active chunks stay untouched until completion."""
    if not Path(doc.storage_path).exists():
        raise FileNotFoundError("File PDF sumber tidak ditemukan di penyimpanan server.")

    next_version = doc.active_version + 1
    job = IngestionJob(
        document_id=doc.id,
        job_type="reindex",
        status="queued",
        target_version=next_version,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def scan_and_register_documents_folder(
    db: Session,
    folder: Path | None = None,
    uploaded_by: str | None = None,
) -> list[tuple[Document, IngestionJob]]:
    """Scans data/documents/ (or custom folder) and queues new PDFs not yet registered."""
    docs_dir, uploads_dir = ensure_storage_dirs()
    target_dir = folder or docs_dir
    if not target_dir.exists():
        return []

    queued: list[tuple[Document, IngestionJob]] = []
    for file_path in sorted(target_dir.iterdir()):
        if not file_path.is_file() or file_path.suffix.lower() != ".pdf":
            continue
        sha256 = compute_sha256_file(file_path)
        existing = db.scalar(select(Document).where(Document.sha256_hash == sha256))
        if existing is not None:
            continue

        content = file_path.read_bytes()
        validate_pdf_bytes(file_path.name, content)

        safe_filename = f"{uuid.uuid4().hex}.pdf"
        storage_path = uploads_dir / safe_filename
        shutil.copy2(file_path, storage_path)

        doc = Document(
            title=_derive_title_from_filename(file_path.name)[:255],
            original_filename=file_path.name[:255],
            storage_path=str(storage_path),
            sha256_hash=sha256,
            file_size_bytes=len(content),
            mime_type="application/pdf",
            status="queued",
            is_active=True,
            active_version=0,
            uploaded_by=uploaded_by,
        )
        db.add(doc)
        db.flush()

        job = IngestionJob(
            document_id=doc.id,
            job_type="ingest",
            status="queued",
            target_version=1,
        )
        db.add(job)
        db.commit()
        db.refresh(doc)
        db.refresh(job)
        queued.append((doc, job))

    return queued


def execute_ingestion_job(
    job_id: str,
    session_factory: sessionmaker | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    chunk_size_tokens: int | None = None,
    chunk_overlap_tokens: int | None = None,
) -> None:
    """
    Executes PDF extraction -> OCR -> cleaning -> chunking -> embedding -> atomic swap.
    On failure during re-index, previously active chunks remain completely intact.
    """
    factory = session_factory or SessionLocal
    provider = embedding_provider or get_embedding_provider()

    db: Session = factory()
    target_version: int | None = None
    doc_id: str | None = None

    try:
        job = db.get(IngestionJob, job_id)
        if job is None:
            logger.error("IngestionJob %s not found.", job_id)
            return
        doc = db.get(Document, job.document_id)
        if doc is None:
            job.status = "failed"
            job.error_message = "Dokumen tidak ditemukan."
            job.completed_at = _utcnow()
            db.commit()
            return

        doc_id = doc.id
        target_version = job.target_version

        job.status = "running"
        job.started_at = _utcnow()
        job.error_message = None
        if doc.active_version == 0:
            doc.status = "running"
        db.commit()

        pdf_path = Path(doc.storage_path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"File PDF tidak ditemukan: {pdf_path.name}")

        # 1. Extract text (and OCR scanned pages)
        extracted_pages = extract_pdf_pages(pdf_path)
        if not extracted_pages:
            raise ValueError("PDF tidak memiliki halaman yang dapat dibaca.")

        job.total_pages = len(extracted_pages)
        job.processed_pages = len(extracted_pages)
        job.ocr_pages = sum(1 for p in extracted_pages if p.is_ocr)
        db.commit()

        # 2. Clean text (remove repeated headers/footers, page numbers, hyphenation)
        cleaned_pairs = clean_document_pages(extracted_pages)

        # 3. Structural & table-aware chunking
        chunk_input = [
            (page.page_number, cleaned_text, page.is_ocr)
            for page, cleaned_text in cleaned_pairs
            if cleaned_text.strip()
        ]
        chunk_drafts = chunk_pages(
            chunk_input,
            chunk_size_tokens=chunk_size_tokens,
            chunk_overlap_tokens=chunk_overlap_tokens,
        )
        if not chunk_drafts:
            raise ValueError(
                "Tidak ada teks yang berhasil diekstrak dari PDF ini. Pastikan PDF memiliki teks atau OCR tersedia."
            )

        # 4. Batch embed chunks with document/section context prefix (BGE-M3 normalized 1024-dim vectors)
        texts_to_embed = [
            (
                f"Dokumen: {doc.title}\nBagian: {c.section_title}\n\n{c.content}"
                if c.section_title
                else f"Dokumen: {doc.title}\n\n{c.content}"
            )
            for c in chunk_drafts
        ]
        embeddings = provider.embed_documents(texts_to_embed)
        if len(embeddings) != len(chunk_drafts):
            raise RuntimeError("Jumlah vektor embedding tidak sesuai dengan jumlah chunk.")

        # 5. Stage new version rows, then atomically swap active_version and clean old version
        short_doc = doc.id.replace("-", "")[:8].upper()

        for page, cleaned_text in cleaned_pairs:
            db.add(
                DocumentPage(
                    document_id=doc.id,
                    version=target_version,
                    page_number=page.page_number,
                    raw_text=page.raw_text,
                    cleaned_text=cleaned_text,
                    is_ocr=page.is_ocr,
                    char_count=len(cleaned_text),
                )
            )

        for draft, vec in zip(chunk_drafts, embeddings, strict=True):
            chunk_code = f"DOC-{short_doc}-C{draft.chunk_index + 1:04d}"
            db.add(
                Chunk(
                    document_id=doc.id,
                    version=target_version,
                    chunk_index=draft.chunk_index,
                    chunk_code=chunk_code,
                    section_title=draft.section_title,
                    page_start=draft.page_start,
                    page_end=draft.page_end,
                    content=draft.content,
                    token_count=draft.token_count,
                    is_table=draft.is_table,
                    is_ocr=draft.is_ocr,
                    metadata_json={
                        "embedding_model": provider.model_name,
                        "document_title": doc.title,
                    },
                    embedding=vec,
                )
            )

        db.flush()

        # Atomic version promotion
        doc.active_version = target_version
        doc.page_count = len(extracted_pages)
        doc.status = "completed"
        doc.error_message = None

        # Remove superseded versions (citations remain intact via snapshots)
        db.execute(
            delete(Chunk).where(Chunk.document_id == doc.id, Chunk.version != target_version)
        )
        db.execute(
            delete(DocumentPage).where(
                DocumentPage.document_id == doc.id, DocumentPage.version != target_version
            )
        )

        job.total_chunks = len(chunk_drafts)
        job.status = "completed"
        job.completed_at = _utcnow()
        db.commit()

        logger.info(
            "Ingestion job %s completed for document %s (v%d, %d pages, %d chunks).",
            job_id,
            doc.id,
            target_version,
            len(extracted_pages),
            len(chunk_drafts),
        )
    except Exception as exc:
        logger.exception("Ingestion job %s failed: %s", job_id, exc)
        db.rollback()
        try:
            # Clean any staged rows from failed target_version while keeping old active_version alive
            if doc_id and target_version is not None:
                doc = db.get(Document, doc_id)
                if doc and doc.active_version != target_version:
                    db.execute(
                        delete(Chunk).where(Chunk.document_id == doc_id, Chunk.version == target_version)
                    )
                    db.execute(
                        delete(DocumentPage).where(
                            DocumentPage.document_id == doc_id, DocumentPage.version == target_version
                        )
                    )
                if doc and doc.active_version == 0:
                    doc.status = "failed"
                    doc.error_message = str(exc)[:1000]
            job = db.get(IngestionJob, job_id)
            if job is not None:
                job.status = "failed"
                job.error_message = str(exc)[:1000]
                job.completed_at = _utcnow()
            db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()


def submit_ingestion_job(job_id: str) -> None:
    """Dispatches ingestion job to background worker pool."""
    _executor.submit(execute_ingestion_job, job_id)

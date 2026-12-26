from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_admin_mutation
from app.core.database import get_db
from app.core.errors import AppError
from app.models import Chunk, Document, IngestionJob, User
from app.schemas.schemas import (
    ChunkPublic,
    DocumentDetail,
    DocumentPublic,
    DocumentUpdateRequest,
    IngestionJobPublic,
    PaginatedResponse,
)
from app.services.ingestion_service import (
    queue_reindex_job,
    register_uploaded_pdf,
    scan_and_register_documents_folder,
    submit_ingestion_job,
)

router = APIRouter(prefix="/api/v1/admin", tags=["admin-documents"])


def _job_to_public(job: IngestionJob, doc_title: str | None = None) -> IngestionJobPublic:
    return IngestionJobPublic(
        id=job.id,
        document_id=job.document_id,
        document_title=doc_title,
        job_type=job.job_type,
        status=job.status,
        target_version=job.target_version,
        total_pages=job.total_pages,
        processed_pages=job.processed_pages,
        total_chunks=job.total_chunks,
        ocr_pages=job.ocr_pages,
        error_message=job.error_message,
        started_at=job.started_at,
        completed_at=job.completed_at,
        created_at=job.created_at,
    )


def _doc_to_public(db: Session, doc: Document) -> DocumentPublic:
    active_chunk_count = 0
    if doc.active_version > 0:
        active_chunk_count = (
            db.scalar(
                select(func.count(Chunk.id)).where(
                    Chunk.document_id == doc.id,
                    Chunk.version == doc.active_version,
                )
            )
            or 0
        )
    latest_job = db.scalar(
        select(IngestionJob)
        .where(IngestionJob.document_id == doc.id)
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
    )
    return DocumentPublic(
        id=doc.id,
        title=doc.title,
        original_filename=doc.original_filename,
        sha256_hash=doc.sha256_hash,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        status=doc.status,
        is_active=doc.is_active,
        active_version=doc.active_version,
        active_chunk_count=active_chunk_count,
        error_message=doc.error_message,
        latest_job=_job_to_public(latest_job, doc.title) if latest_job else None,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


@router.get("/documents", response_model=PaginatedResponse[DocumentPublic])
def list_documents(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = select(Document)
    if status:
        q = q.where(Document.status == status)
    if is_active is not None:
        q = q.where(Document.is_active.is_(is_active))
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.where(Document.title.ilike(like) | Document.original_filename.ilike(like))

    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    docs = db.scalars(
        q.order_by(Document.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return PaginatedResponse(
        items=[_doc_to_public(db, d) for d in docs],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/documents/upload", response_model=DocumentPublic, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    content = await file.read()
    try:
        doc, job = register_uploaded_pdf(
            db=db,
            original_filename=file.filename or "dokumen.pdf",
            content=content,
            title=title,
            uploaded_by=admin.id,
        )
    except FileExistsError as exc:
        raise AppError(status_code=409, code="CONFLICT", message=str(exc)) from None
    except ValueError as exc:
        raise AppError(status_code=422, code="VALIDATION_ERROR", message=str(exc)) from None

    submit_ingestion_job(job.id)
    return _doc_to_public(db, doc)


@router.post("/documents/sync-folder")
def sync_documents_folder(
    admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    try:
        queued = scan_and_register_documents_folder(db=db, uploaded_by=admin.id)
    except ValueError as exc:
        raise AppError(status_code=422, code="VALIDATION_ERROR", message=str(exc)) from None

    for _doc, job in queued:
        submit_ingestion_job(job.id)

    return {
        "queued_count": len(queued),
        "documents": [_doc_to_public(db, doc) for doc, _ in queued],
    }


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document_detail(
    document_id: str,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if doc is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Dokumen tidak ditemukan.")
    base = _doc_to_public(db, doc)
    jobs = db.scalars(
        select(IngestionJob)
        .where(IngestionJob.document_id == doc.id)
        .order_by(IngestionJob.created_at.desc())
        .limit(20)
    ).all()
    return DocumentDetail(
        **base.model_dump(),
        jobs=[_job_to_public(j, doc.title) for j in jobs],
    )


@router.get("/documents/{document_id}/chunks", response_model=PaginatedResponse[ChunkPublic])
def list_document_chunks(
    document_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    page_number: int | None = Query(default=None, ge=1),
    search: str | None = Query(default=None, max_length=200),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if doc is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Dokumen tidak ditemukan.")
    if doc.active_version == 0:
        return PaginatedResponse(items=[], total=0, page=page, page_size=page_size)

    q = select(Chunk).where(
        Chunk.document_id == doc.id,
        Chunk.version == doc.active_version,
    )
    if page_number is not None:
        q = q.where(Chunk.page_start <= page_number, Chunk.page_end >= page_number)
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.where(Chunk.content.ilike(like) | Chunk.section_title.ilike(like))

    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(
        q.order_by(Chunk.chunk_index.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PaginatedResponse(
        items=[
            ChunkPublic(
                id=c.id,
                document_id=c.document_id,
                version=c.version,
                chunk_index=c.chunk_index,
                chunk_code=c.chunk_code,
                section_title=c.section_title,
                page_start=c.page_start,
                page_end=c.page_end,
                content=c.content,
                token_count=c.token_count,
                is_table=c.is_table,
                is_ocr=c.is_ocr,
                created_at=c.created_at,
            )
            for c in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.patch("/documents/{document_id}", response_model=DocumentPublic)
def update_document(
    document_id: str,
    body: DocumentUpdateRequest,
    _admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if doc is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Dokumen tidak ditemukan.")
    if body.title is not None:
        doc.title = body.title.strip()
    if body.is_active is not None:
        doc.is_active = body.is_active
    db.commit()
    db.refresh(doc)
    return _doc_to_public(db, doc)


@router.post("/documents/{document_id}/reindex", response_model=IngestionJobPublic)
def reindex_document(
    document_id: str,
    _admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if doc is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Dokumen tidak ditemukan.")
    try:
        job = queue_reindex_job(db, doc)
    except FileNotFoundError as exc:
        raise AppError(status_code=404, code="NOT_FOUND", message=str(exc)) from None

    submit_ingestion_job(job.id)
    return _job_to_public(job, doc.title)


@router.delete("/documents/{document_id}")
def delete_document(
    document_id: str,
    _admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    doc = db.get(Document, document_id)
    if doc is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Dokumen tidak ditemukan.")
    storage_path = Path(doc.storage_path)
    db.delete(doc)
    db.commit()

    # Best-effort remove stored file from uploads folder (snapshots in message_citations stay intact)
    try:
        if storage_path.exists() and storage_path.is_file():
            storage_path.unlink()
    except OSError:
        pass
    return {"message": "Dokumen berhasil dihapus."}


@router.get("/ingestion-jobs", response_model=PaginatedResponse[IngestionJobPublic])
def list_ingestion_jobs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = select(IngestionJob, Document.title).join(Document, IngestionJob.document_id == Document.id)
    if status:
        q = q.where(IngestionJob.status == status)

    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.execute(
        q.order_by(IngestionJob.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PaginatedResponse(
        items=[_job_to_public(job, title) for job, title in rows],
        total=total,
        page=page,
        page_size=page_size,
    )

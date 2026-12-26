from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_admin_mutation
from app.core.database import get_db
from app.core.errors import AppError
from app.core.security import hash_password
from app.models import (
    Chunk,
    Conversation,
    Document,
    IngestionJob,
    QueryTelemetry,
    StarterPrompt,
    User,
)
from app.rag.gemini_client import LLMServiceError
from app.rag.pipeline import run_rag_query
from app.schemas.schemas import (
    AdminDashboardMetrics,
    CitationPublic,
    CreateUserRequest,
    IngestionJobPublic,
    PaginatedResponse,
    RetrievedChunkDebug,
    StarterPromptCreate,
    StarterPromptPublic,
    StarterPromptUpdate,
    TestingQueryRequest,
    TestingQueryResponse,
    UserPublic,
)

router = APIRouter(prefix="/api/v1/admin", tags=["admin-ops"])


@router.get("/dashboard", response_model=AdminDashboardMetrics)
def get_admin_dashboard(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    total_documents = db.scalar(select(func.count(Document.id))) or 0
    active_documents = (
        db.scalar(
            select(func.count(Document.id)).where(
                Document.is_active.is_(True),
                Document.status == "completed",
                Document.active_version > 0,
            )
        )
        or 0
    )
    total_chunks = (
        db.scalar(
            select(func.count(Chunk.id))
            .join(Document, Chunk.document_id == Document.id)
            .where(Chunk.version == Document.active_version, Document.active_version > 0)
        )
        or 0
    )
    total_conversations = db.scalar(select(func.count(Conversation.id))) or 0

    total_questions = db.scalar(select(func.count(QueryTelemetry.id))) or 0
    oos_count = (
        db.scalar(
            select(func.count(QueryTelemetry.id)).where(QueryTelemetry.is_out_of_scope.is_(True))
        )
        or 0
    )
    avg_latency = db.scalar(select(func.avg(QueryTelemetry.latency_ms)))

    oos_ratio = round(oos_count / total_questions, 4) if total_questions > 0 else None
    avg_latency_ms = round(float(avg_latency), 2) if avg_latency is not None else None

    latest_row = db.execute(
        select(IngestionJob, Document.title)
        .join(Document, IngestionJob.document_id == Document.id)
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
    ).first()
    latest_job = None
    if latest_row:
        job, doc_title = latest_row
        latest_job = IngestionJobPublic(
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

    return AdminDashboardMetrics(
        total_documents=total_documents,
        active_documents=active_documents,
        total_chunks=total_chunks,
        total_conversations=total_conversations,
        total_questions=total_questions,
        out_of_scope_ratio=oos_ratio,
        avg_latency_ms=avg_latency_ms,
        latest_ingestion_job=latest_job,
    )


@router.post("/testing/query", response_model=TestingQueryResponse)
def admin_testing_query(
    body: TestingQueryRequest,
    _admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    try:
        res = run_rag_query(
            db=db,
            question=body.question,
            history=None,
            top_k=body.top_k,
            similarity_threshold=body.similarity_threshold,
        )
    except LLMServiceError as exc:
        raise AppError(status_code=exc.status_code, code=exc.code, message=exc.message) from None

    return TestingQueryResponse(
        question=res.question,
        top_k=res.top_k,
        similarity_threshold=res.similarity_threshold,
        retrieved_chunks=[
            RetrievedChunkDebug(
                chunk_id=c.chunk_id,
                chunk_code=c.chunk_code,
                document_id=c.document_id,
                document_title=c.document_title,
                section_title=c.section_title,
                page_start=c.page_start,
                page_end=c.page_end,
                content=c.content,
                token_count=c.token_count,
                similarity_score=c.similarity_score,
                selected_for_context=c.chunk_code in res.selected_chunk_codes,
            )
            for c in res.retrieved_chunks
        ],
        final_context=res.final_context,
        answerable=res.answerable,
        is_out_of_scope=res.is_out_of_scope,
        out_of_scope_reason=res.out_of_scope_reason,
        answer=res.answer,
        citations=[
            CitationPublic(
                chunk_id=c.chunk_id,
                chunk_code=c.chunk_code,
                document_id=c.document_id,
                document_title=c.document_title,
                section_title=c.section_title,
                page_start=c.page_start,
                page_end=c.page_end,
                excerpt=c.excerpt,
                similarity_score=c.similarity_score,
            )
            for c in res.citations
        ],
        max_similarity=res.max_similarity,
        model_version=res.model_version,
        latency_ms=res.latency_ms,
    )


# --- Starter Prompts Management ---
@router.get("/starter-prompts", response_model=list[StarterPromptPublic])
def admin_list_starter_prompts(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(StarterPrompt).order_by(StarterPrompt.sort_order.asc(), StarterPrompt.created_at.asc())
    ).all()
    return [
        StarterPromptPublic(
            id=p.id,
            label=p.label,
            prompt_text=p.prompt_text,
            is_active=p.is_active,
            sort_order=p.sort_order,
            created_at=p.created_at,
        )
        for p in rows
    ]


@router.post("/starter-prompts", response_model=StarterPromptPublic, status_code=201)
def admin_create_starter_prompt(
    body: StarterPromptCreate,
    admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    prompt = StarterPrompt(
        label=body.label.strip(),
        prompt_text=body.prompt_text.strip(),
        is_active=body.is_active,
        sort_order=body.sort_order,
        created_by=admin.id,
    )
    db.add(prompt)
    db.commit()
    db.refresh(prompt)
    return StarterPromptPublic(
        id=prompt.id,
        label=prompt.label,
        prompt_text=prompt.prompt_text,
        is_active=prompt.is_active,
        sort_order=prompt.sort_order,
        created_at=prompt.created_at,
    )


@router.patch("/starter-prompts/{prompt_id}", response_model=StarterPromptPublic)
def admin_update_starter_prompt(
    prompt_id: str,
    body: StarterPromptUpdate,
    _admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    prompt = db.get(StarterPrompt, prompt_id)
    if prompt is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Prompt starter tidak ditemukan.")
    if body.label is not None:
        prompt.label = body.label.strip()
    if body.prompt_text is not None:
        prompt.prompt_text = body.prompt_text.strip()
    if body.is_active is not None:
        prompt.is_active = body.is_active
    if body.sort_order is not None:
        prompt.sort_order = body.sort_order
    db.commit()
    db.refresh(prompt)
    return StarterPromptPublic(
        id=prompt.id,
        label=prompt.label,
        prompt_text=prompt.prompt_text,
        is_active=prompt.is_active,
        sort_order=prompt.sort_order,
        created_at=prompt.created_at,
    )


@router.delete("/starter-prompts/{prompt_id}")
def admin_delete_starter_prompt(
    prompt_id: str,
    _admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    prompt = db.get(StarterPrompt, prompt_id)
    if prompt is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Prompt starter tidak ditemukan.")
    db.delete(prompt)
    db.commit()
    return {"message": "Prompt starter berhasil dihapus."}


# --- Users Management ---
@router.get("/users", response_model=PaginatedResponse[UserPublic])
def admin_list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = select(User)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(
        q.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return PaginatedResponse(
        items=[
            UserPublic(
                id=u.id,
                email=u.email,
                nim=u.nim,
                full_name=u.full_name,
                role=u.role,
                is_active=u.is_active,
                created_at=u.created_at,
            )
            for u in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/users", response_model=UserPublic, status_code=201)
def admin_create_user(
    body: CreateUserRequest,
    _admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    email_norm = body.email.strip().lower()
    if db.scalar(select(User).where(User.email == email_norm)) is not None:
        raise AppError(status_code=409, code="CONFLICT", message="Email sudah terdaftar.")
    nim_norm = body.nim.strip() if body.nim and body.nim.strip() else None
    if nim_norm and db.scalar(select(User).where(User.nim == nim_norm)) is not None:
        raise AppError(status_code=409, code="CONFLICT", message="NIM sudah terdaftar.")

    user = User(
        email=email_norm,
        nim=nim_norm,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role=body.role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserPublic(
        id=user.id,
        email=user.email,
        nim=user.nim,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
    )

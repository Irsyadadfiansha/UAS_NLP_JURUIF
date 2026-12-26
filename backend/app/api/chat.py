from __future__ import annotations

import json
from collections.abc import Iterator

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthContext,
    get_auth_context,
    get_client_ip,
    get_current_user,
    require_authenticated_mutation,
    require_csrf,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError
from app.core.rate_limit import rate_limiter
from app.models import (
    Conversation,
    Message,
    MessageCitation,
    QueryTelemetry,
    StarterPrompt,
    User,
)
from app.rag.gemini_client import LLMServiceError
from app.rag.pipeline import run_rag_query
from app.schemas.schemas import (
    ChatStreamRequest,
    CitationPublic,
    ConversationDetail,
    ConversationSummary,
    ConversationUpdateRequest,
    MessagePublic,
    PaginatedResponse,
    StarterPromptPublic,
)

router = APIRouter(prefix="/api/v1", tags=["chat"])


def _sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _chunk_text_for_stream(text: str, words_per_chunk: int = 4) -> list[str]:
    if not text:
        return []
    tokens = text.split(" ")
    pieces: list[str] = []
    for i in range(0, len(tokens), words_per_chunk):
        part = " ".join(tokens[i : i + words_per_chunk])
        if i + words_per_chunk < len(tokens):
            part += " "
        pieces.append(part)
    return pieces


@router.get("/starter-prompts")
def list_public_starter_prompts(db: Session = Depends(get_db)):
    rows = db.scalars(
        select(StarterPrompt)
        .where(StarterPrompt.is_active.is_(True))
        .order_by(StarterPrompt.sort_order.asc(), StarterPrompt.created_at.asc())
    ).all()
    return {
        "items": [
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
    }


@router.post("/chat/stream")
def chat_stream(
    body: ChatStreamRequest,
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    _csrf: None = Depends(require_csrf),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    user = ctx.user
    is_guest = user is None

    question = body.question.strip()
    if not question:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Pertanyaan tidak boleh kosong.",
        )
    if len(question) > settings.max_question_length:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message=f"Panjang pertanyaan melebihi batas {settings.max_question_length} karakter.",
        )

    # Rate limit: stricter for guests, higher for logged-in students/admins
    if is_guest:
        ip = get_client_ip(request)
        allowed, retry_after = rate_limiter.check(
            f"chat:guest:{ip}",
            max_requests=settings.guest_chat_rate_limit_per_min,
            window_seconds=60,
        )
    else:
        allowed, retry_after = rate_limiter.check(
            f"chat:user:{user.id}",
            max_requests=settings.student_chat_rate_limit_per_min,
            window_seconds=60,
        )

    if not allowed:
        raise AppError(
            status_code=429,
            code="RATE_LIMITED",
            message=f"Batas permintaan tercapai. Silakan tunggu {retry_after} detik sebelum bertanya kembali.",
            details={"retry_after_seconds": retry_after, "is_guest": is_guest},
            headers={"Retry-After": str(retry_after)},
        )

    # Resolve or create conversation ONLY for authenticated users (never store guest history)
    conversation: Conversation | None = None
    history_payload: list[dict[str, str]] = []

    if user is not None:
        if body.conversation_id:
            conversation = db.get(Conversation, body.conversation_id)
            if conversation is None:
                raise AppError(
                    status_code=404,
                    code="NOT_FOUND",
                    message="Percakapan tidak ditemukan.",
                )
            if conversation.user_id != user.id:
                raise AppError(
                    status_code=403,
                    code="FORBIDDEN",
                    message="Anda tidak memiliki akses ke percakapan ini.",
                )
            prev_msgs = db.scalars(
                select(Message)
                .where(Message.conversation_id == conversation.id)
                .order_by(Message.created_at.desc())
                .limit(6)
            ).all()
            history_payload = [
                {"role": m.role, "content": m.content} for m in reversed(prev_msgs)
            ]
        else:
            auto_title = question[:70] + ("..." if len(question) > 70 else "")
            conversation = Conversation(user_id=user.id, title=auto_title)
            db.add(conversation)
            db.commit()
            db.refresh(conversation)
    else:
        # Guest sends short ephemeral history from browser memory (not persisted)
        history_payload = [
            {"role": item.role, "content": item.content} for item in body.history[-6:]
        ]

    def event_generator() -> Iterator[str]:
        nonlocal conversation
        try:
            rag_result = run_rag_query(
                db=db,
                question=question,
                history=history_payload,
            )
        except LLMServiceError as exc:
            yield _sse_event("error", {"code": exc.code, "message": exc.message})
            return
        except Exception:
            yield _sse_event(
                "error",
                {
                    "code": "INTERNAL_ERROR",
                    "message": "Terjadi kesalahan saat memproses pertanyaan Anda. Silakan coba lagi.",
                },
            )
            return

        assistant_msg_id: str | None = None

        # Persist ONLY for authenticated student/admin
        if user is not None and conversation is not None:
            user_msg = Message(
                conversation_id=conversation.id,
                role="user",
                content=question,
            )
            db.add(user_msg)
            assistant_msg = Message(
                conversation_id=conversation.id,
                role="assistant",
                content=rag_result.answer,
                rewritten_query=rag_result.rewritten_query,
                is_out_of_scope=rag_result.is_out_of_scope,
                out_of_scope_reason=rag_result.out_of_scope_reason,
                max_similarity=rag_result.max_similarity,
                model_version=rag_result.model_version,
                latency_ms=rag_result.latency_ms,
            )
            db.add(assistant_msg)
            db.flush()

            for cit in rag_result.citations:
                db.add(
                    MessageCitation(
                        message_id=assistant_msg.id,
                        chunk_id=cit.chunk_id,
                        document_id=cit.document_id,
                        document_title_snapshot=cit.document_title,
                        chunk_code_snapshot=cit.chunk_code,
                        section_title_snapshot=cit.section_title,
                        page_start_snapshot=cit.page_start,
                        page_end_snapshot=cit.page_end,
                        excerpt_snapshot=cit.excerpt,
                        similarity_score=cit.similarity_score,
                    )
                )

            conversation.updated_at = assistant_msg.created_at
            db.commit()
            assistant_msg_id = assistant_msg.id

        # Record anonymous aggregate telemetry (no text, no user ID)
        db.add(
            QueryTelemetry(
                is_guest=is_guest,
                is_out_of_scope=rag_result.is_out_of_scope,
                latency_ms=rag_result.latency_ms,
                max_similarity=rag_result.max_similarity,
            )
        )
        db.commit()

        # 1. Emit metadata
        yield _sse_event(
            "meta",
            {
                "conversation_id": conversation.id if conversation else None,
                "conversation_title": conversation.title if conversation else None,
                "message_id": assistant_msg_id,
                "rewritten_query": rag_result.rewritten_query,
            },
        )

        # 2. Stream validated answer text incrementally
        for part in _chunk_text_for_stream(rag_result.answer):
            yield _sse_event("delta", {"text": part})

        # 3. Emit citations ONLY after backend verification against DB
        yield _sse_event(
            "citations",
            {
                "citations": [
                    {
                        "chunk_id": c.chunk_id,
                        "chunk_code": c.chunk_code,
                        "document_id": c.document_id,
                        "document_title": c.document_title,
                        "section_title": c.section_title,
                        "page_start": c.page_start,
                        "page_end": c.page_end,
                        "excerpt": c.excerpt,
                        "similarity_score": c.similarity_score,
                    }
                    for c in rag_result.citations
                ]
            },
        )

        # 4. Emit completion status
        yield _sse_event(
            "done",
            {
                "is_out_of_scope": rag_result.is_out_of_scope,
                "out_of_scope_reason": rag_result.out_of_scope_reason,
                "model_version": rag_result.model_version,
                "latency_ms": rag_result.latency_ms,
                "max_similarity": rag_result.max_similarity,
            },
        )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/conversations", response_model=PaginatedResponse[ConversationSummary])
def list_conversations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    base_q = select(Conversation).where(Conversation.user_id == user.id)
    if search and search.strip():
        base_q = base_q.where(Conversation.title.ilike(f"%{search.strip()}%"))

    total = db.scalar(select(func.count()).select_from(base_q.subquery())) or 0
    rows = db.scalars(
        base_q.order_by(Conversation.updated_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items: list[ConversationSummary] = []
    for conv in rows:
        msg_count = (
            db.scalar(select(func.count(Message.id)).where(Message.conversation_id == conv.id))
            or 0
        )
        items.append(
            ConversationSummary(
                id=conv.id,
                title=conv.title,
                message_count=msg_count,
                created_at=conv.created_at,
                updated_at=conv.updated_at,
            )
        )
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Percakapan tidak ditemukan.")
    if conv.user_id != user.id:
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="Anda tidak berwenang mengakses percakapan ini.",
        )

    messages = db.scalars(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.created_at.asc())
    ).all()

    msg_publics: list[MessagePublic] = []
    for m in messages:
        cits = db.scalars(
            select(MessageCitation)
            .where(MessageCitation.message_id == m.id)
            .order_by(MessageCitation.created_at.asc())
        ).all()
        msg_publics.append(
            MessagePublic(
                id=m.id,
                role=m.role,
                content=m.content,
                rewritten_query=m.rewritten_query,
                is_out_of_scope=m.is_out_of_scope,
                out_of_scope_reason=m.out_of_scope_reason,
                max_similarity=m.max_similarity,
                model_version=m.model_version,
                latency_ms=m.latency_ms,
                created_at=m.created_at,
                citations=[
                    CitationPublic(
                        id=c.id,
                        chunk_id=c.chunk_id,
                        chunk_code=c.chunk_code_snapshot,
                        document_id=c.document_id,
                        document_title=c.document_title_snapshot,
                        section_title=c.section_title_snapshot,
                        page_start=c.page_start_snapshot,
                        page_end=c.page_end_snapshot,
                        excerpt=c.excerpt_snapshot,
                        similarity_score=c.similarity_score,
                    )
                    for c in cits
                ],
            )
        )

    return ConversationDetail(
        id=conv.id,
        title=conv.title,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=msg_publics,
    )


@router.patch("/conversations/{conversation_id}", response_model=ConversationSummary)
def update_conversation(
    conversation_id: str,
    body: ConversationUpdateRequest,
    user: User = Depends(require_authenticated_mutation),
    db: Session = Depends(get_db),
):
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Percakapan tidak ditemukan.")
    if conv.user_id != user.id:
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="Anda tidak berwenang mengubah percakapan ini.",
        )

    conv.title = body.title.strip()
    db.commit()
    db.refresh(conv)
    msg_count = (
        db.scalar(select(func.count(Message.id)).where(Message.conversation_id == conv.id)) or 0
    )
    return ConversationSummary(
        id=conv.id,
        title=conv.title,
        message_count=msg_count,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    user: User = Depends(require_authenticated_mutation),
    db: Session = Depends(get_db),
):
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Percakapan tidak ditemukan.")
    if conv.user_id != user.id:
        raise AppError(
            status_code=403,
            code="FORBIDDEN",
            message="Anda tidak berwenang menghapus percakapan ini.",
        )

    db.delete(conv)
    db.commit()
    return {"message": "Percakapan berhasil dihapus."}

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


# --- Auth & Users ---
class UserPublic(BaseModel):
    id: str
    email: str
    nim: str | None = None
    full_name: str
    role: str
    is_active: bool = True
    created_at: datetime | None = None


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=2, max_length=255)
    password: str = Field(..., min_length=4, max_length=128)


class AuthResponse(BaseModel):
    user: UserPublic | None
    csrf_token: str | None = None


class CreateUserRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    nim: str | None = Field(default=None, max_length=64)
    full_name: str = Field(..., min_length=2, max_length=160)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(default="student", pattern="^(student|admin)$")


# --- Starter Prompts ---
class StarterPromptPublic(BaseModel):
    id: str
    label: str
    prompt_text: str
    is_active: bool
    sort_order: int
    created_at: datetime | None = None


class StarterPromptCreate(BaseModel):
    label: str = Field(..., min_length=2, max_length=120)
    prompt_text: str = Field(..., min_length=3, max_length=1000)
    is_active: bool = True
    sort_order: int = 0


class StarterPromptUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=2, max_length=120)
    prompt_text: str | None = Field(default=None, min_length=3, max_length=1000)
    is_active: bool | None = None
    sort_order: int | None = None


# --- Chat & Conversations ---
class ChatHistoryItem(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., min_length=1, max_length=4000)


class ChatStreamRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    conversation_id: str | None = None
    history: list[ChatHistoryItem] = Field(default_factory=list, max_length=10)


class CitationPublic(BaseModel):
    id: str | None = None
    chunk_id: str | None = None
    chunk_code: str
    document_id: str | None = None
    document_title: str
    section_title: str | None = None
    page_start: int
    page_end: int
    excerpt: str
    similarity_score: float


class MessagePublic(BaseModel):
    id: str
    role: str
    content: str
    rewritten_query: str | None = None
    is_out_of_scope: bool = False
    out_of_scope_reason: str | None = None
    max_similarity: float | None = None
    model_version: str | None = None
    latency_ms: int | None = None
    citations: list[CitationPublic] = Field(default_factory=list)
    created_at: datetime


class ConversationSummary(BaseModel):
    id: str
    title: str
    message_count: int = 0
    created_at: datetime
    updated_at: datetime


class ConversationDetail(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[MessagePublic]


class ConversationUpdateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


# --- Documents & Ingestion ---
class IngestionJobPublic(BaseModel):
    id: str
    document_id: str
    document_title: str | None = None
    job_type: str
    status: str
    target_version: int
    total_pages: int
    processed_pages: int
    total_chunks: int
    ocr_pages: int
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class DocumentPublic(BaseModel):
    id: str
    title: str
    original_filename: str
    sha256_hash: str
    file_size_bytes: int
    page_count: int
    status: str
    is_active: bool
    active_version: int
    active_chunk_count: int = 0
    error_message: str | None = None
    latest_job: IngestionJobPublic | None = None
    created_at: datetime
    updated_at: datetime


class DocumentDetail(DocumentPublic):
    jobs: list[IngestionJobPublic] = Field(default_factory=list)


class DocumentUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    is_active: bool | None = None


class ChunkPublic(BaseModel):
    id: str
    document_id: str
    version: int
    chunk_index: int
    chunk_code: str
    section_title: str | None = None
    page_start: int
    page_end: int
    content: str
    token_count: int
    is_table: bool
    is_ocr: bool
    created_at: datetime


# --- Admin Dashboard ---
class AdminDashboardMetrics(BaseModel):
    total_documents: int
    active_documents: int
    total_chunks: int
    total_conversations: int
    total_questions: int
    out_of_scope_ratio: float | None
    avg_latency_ms: float | None
    latest_ingestion_job: IngestionJobPublic | None = None


# --- Admin Testing ---
class TestingQueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=7, ge=1, le=20)
    similarity_threshold: float = Field(default=0.50, ge=0.0, le=1.0)


class RetrievedChunkDebug(BaseModel):
    chunk_id: str
    chunk_code: str
    document_id: str
    document_title: str
    section_title: str | None = None
    page_start: int
    page_end: int
    content: str
    token_count: int
    similarity_score: float
    selected_for_context: bool


class TestingQueryResponse(BaseModel):
    question: str
    top_k: int
    similarity_threshold: float
    retrieved_chunks: list[RetrievedChunkDebug]
    final_context: str
    answerable: bool
    is_out_of_scope: bool
    out_of_scope_reason: str | None = None
    answer: str
    citations: list[CitationPublic]
    max_similarity: float | None = None
    model_version: str | None = None
    latency_ms: int


# --- Admin Evaluation ---
class EvalCasePublic(BaseModel):
    id: str
    question: str
    expected_answer: str | None = None
    expected_document: str | None = None
    expected_page: int | None = None
    is_in_scope: bool
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class EvalCaseCreate(BaseModel):
    question: str = Field(..., min_length=3, max_length=2000)
    expected_answer: str | None = None
    expected_document: str | None = Field(default=None, max_length=255)
    expected_page: int | None = Field(default=None, ge=1)
    is_in_scope: bool = True
    notes: str | None = None


class EvalCaseUpdate(BaseModel):
    question: str | None = Field(default=None, min_length=3, max_length=2000)
    expected_answer: str | None = None
    expected_document: str | None = Field(default=None, max_length=255)
    expected_page: int | None = Field(default=None, ge=1)
    is_in_scope: bool | None = None
    notes: str | None = None


class EvalRunCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    top_k: int | None = Field(default=None, ge=1, le=20)
    similarity_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    use_llm_judge: bool = True


class EvalRunPublic(BaseModel):
    id: str
    name: str
    status: str
    config_json: dict[str, Any]
    metrics_json: dict[str, Any]
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class EvalResultPublic(BaseModel):
    id: str
    eval_run_id: str
    eval_case_id: str | None = None
    question_snapshot: str
    expected_answer_snapshot: str | None = None
    expected_document_snapshot: str | None = None
    expected_page_snapshot: int | None = None
    is_in_scope_expected: bool
    predicted_in_scope: bool
    actual_answer: str
    retrieved_chunks_json: list[dict[str, Any]]
    cited_sources_json: list[dict[str, Any]]
    hit_at_k: bool | None = None
    recall_at_k: float | None = None
    reciprocal_rank: float | None = None
    citation_doc_match: bool | None = None
    citation_page_match: bool | None = None
    llm_faithfulness: float | None = None
    llm_relevance: float | None = None
    llm_judge_notes: str | None = None
    manual_faithfulness: float | None = None
    manual_relevance: float | None = None
    manual_review_notes: str | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    latency_ms: int
    model_version: str | None = None
    created_at: datetime


class EvalManualReviewRequest(BaseModel):
    manual_faithfulness: float = Field(..., ge=0.0, le=1.0)
    manual_relevance: float = Field(..., ge=0.0, le=1.0)
    manual_review_notes: str | None = Field(default=None, max_length=2000)

from __future__ import annotations

import time
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.rag.context_assembler import assemble_context
from app.rag.conversational import detect_conversational_intent
from app.rag.embeddings import EmbeddingProvider, get_embedding_provider
from app.rag.gemini_client import LLMClientProtocol, get_llm_client
from app.rag.prompts import NO_DOCUMENTS_MESSAGE, OUT_OF_SCOPE_MESSAGE
from app.rag.retriever import (
    RetrievedChunk,
    count_active_documents_and_chunks,
    retrieve_top_k_chunks,
)


@dataclass
class ValidatedCitation:
    chunk_id: str
    chunk_code: str
    document_id: str
    document_title: str
    section_title: str | None
    page_start: int
    page_end: int
    excerpt: str
    similarity_score: float


@dataclass
class RAGQueryResult:
    question: str
    rewritten_query: str | None
    top_k: int
    similarity_threshold: float
    retrieved_chunks: list[RetrievedChunk] = field(default_factory=list)
    selected_chunk_codes: set[str] = field(default_factory=set)
    final_context: str = ""
    answerable: bool = False
    is_out_of_scope: bool = True
    out_of_scope_reason: str | None = None
    answer: str = OUT_OF_SCOPE_MESSAGE
    citations: list[ValidatedCitation] = field(default_factory=list)
    max_similarity: float | None = None
    model_version: str | None = None
    latency_ms: int = 0


def validate_citations_against_context(
    cited_chunk_ids: list[str],
    selected_by_code: dict[str, RetrievedChunk],
) -> list[ValidatedCitation]:
    
    seen: set[str] = set()
    validated: list[ValidatedCitation] = []
    for code in cited_chunk_ids:
        clean_code = code.strip()
        if not clean_code or clean_code in seen:
            continue
        chunk = selected_by_code.get(clean_code)
        if chunk is None:
            continue
        seen.add(clean_code)
        excerpt = chunk.content.strip()
        if len(excerpt) > 800:
            excerpt = excerpt[:797].rstrip() + "..."
        validated.append(
            ValidatedCitation(
                chunk_id=chunk.chunk_id,
                chunk_code=chunk.chunk_code,
                document_id=chunk.document_id,
                document_title=chunk.document_title,
                section_title=chunk.section_title,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                excerpt=excerpt,
                similarity_score=chunk.similarity_score,
            )
        )
    return validated


def run_rag_query(
    db: Session,
    question: str,
    history: list[dict[str, str]] | None = None,
    top_k: int | None = None,
    similarity_threshold: float | None = None,
    max_context_tokens: int | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    llm_client: LLMClientProtocol | None = None,
) -> RAGQueryResult:
    
    start_ts = time.perf_counter()
    settings = get_settings()
    k = top_k if top_k is not None else settings.retrieval_top_k
    threshold = (
        similarity_threshold
        if similarity_threshold is not None
        else settings.similarity_threshold
    )
    embedder = embedding_provider or get_embedding_provider()
    llm = llm_client or get_llm_client()

    clean_question = question.strip()

    active_doc_count, active_chunk_count = count_active_documents_and_chunks(db)
    has_active_docs = active_doc_count > 0 and active_chunk_count > 0

    conv_match = detect_conversational_intent(clean_question, has_active_docs=has_active_docs)
    if conv_match is not None:
        elapsed = int((time.perf_counter() - start_ts) * 1000)
        return RAGQueryResult(
            question=clean_question,
            rewritten_query=None,
            top_k=k,
            similarity_threshold=threshold,
            answerable=True,
            is_out_of_scope=False,
            out_of_scope_reason=None,
            answer=conv_match.reply,
            citations=[],
            max_similarity=None,
            model_version=None,
            latency_ms=elapsed,
        )

    if not has_active_docs:
        elapsed = int((time.perf_counter() - start_ts) * 1000)
        return RAGQueryResult(
            question=clean_question,
            rewritten_query=None,
            top_k=k,
            similarity_threshold=threshold,
            answerable=False,
            is_out_of_scope=True,
            out_of_scope_reason="no_documents",
            answer=NO_DOCUMENTS_MESSAGE,
            citations=[],
            max_similarity=None,
            model_version=None,
            latency_ms=elapsed,
        )

    rewritten_query: str | None = None
    retrieval_query = clean_question
    if history:
        rewritten = llm.rewrite_query(clean_question, history)
        if rewritten and rewritten.strip() and rewritten.strip() != clean_question:
            rewritten_query = rewritten.strip()
            retrieval_query = rewritten_query

    query_vec = embedder.embed_query(retrieval_query)
    retrieved = retrieve_top_k_chunks(db, query_vec, top_k=k, query_text=retrieval_query)
    max_sim = max((c.similarity_score for c in retrieved), default=0.0)

    if not retrieved or max_sim < threshold:
        elapsed = int((time.perf_counter() - start_ts) * 1000)
        return RAGQueryResult(
            question=clean_question,
            rewritten_query=rewritten_query,
            top_k=k,
            similarity_threshold=threshold,
            retrieved_chunks=retrieved,
            selected_chunk_codes=set(),
            final_context="",
            answerable=False,
            is_out_of_scope=True,
            out_of_scope_reason="threshold",
            answer=OUT_OF_SCOPE_MESSAGE,
            citations=[],
            max_similarity=max_sim if retrieved else None,
            model_version=None,
            latency_ms=elapsed,
        )

    assembled = assemble_context(retrieved, max_context_tokens=max_context_tokens)
    selected_codes = set(assembled.selected_by_code.keys())

    gen = llm.generate_answer(retrieval_query, assembled.formatted_context)

    if not gen.answerable or not gen.answer.strip():
        elapsed = int((time.perf_counter() - start_ts) * 1000)
        return RAGQueryResult(
            question=clean_question,
            rewritten_query=rewritten_query,
            top_k=k,
            similarity_threshold=threshold,
            retrieved_chunks=retrieved,
            selected_chunk_codes=selected_codes,
            final_context=assembled.formatted_context,
            answerable=False,
            is_out_of_scope=True,
            out_of_scope_reason="llm_unanswerable",
            answer=OUT_OF_SCOPE_MESSAGE,
            citations=[],
            max_similarity=max_sim,
            model_version=gen.model_version,
            latency_ms=elapsed,
        )

    validated_citations = validate_citations_against_context(
        gen.cited_chunk_ids, assembled.selected_by_code
    )
    elapsed = int((time.perf_counter() - start_ts) * 1000)
    return RAGQueryResult(
        question=clean_question,
        rewritten_query=rewritten_query,
        top_k=k,
        similarity_threshold=threshold,
        retrieved_chunks=retrieved,
        selected_chunk_codes=selected_codes,
        final_context=assembled.formatted_context,
        answerable=True,
        is_out_of_scope=False,
        out_of_scope_reason=None,
        answer=gen.answer.strip(),
        citations=validated_citations,
        max_similarity=max_sim,
        model_version=gen.model_version,
        latency_ms=elapsed,
    )

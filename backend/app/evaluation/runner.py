from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.evaluation.metrics import (
    aggregate_run_metrics,
    evaluate_citation_case,
    evaluate_retrieval_case,
)
from app.models import EvalCase, EvalResult, EvalRun
from app.rag.embeddings import EmbeddingProvider, get_embedding_provider
from app.rag.gemini_client import LLMClientProtocol, get_llm_client
from app.rag.pipeline import run_rag_query

logger = logging.getLogger(__name__)

_eval_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="juruif-eval")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_eval_run(
    db: Session,
    name: str,
    created_by: str | None = None,
    top_k: int | None = None,
    similarity_threshold: float | None = None,
    use_llm_judge: bool = True,
) -> EvalRun:
    settings = get_settings()
    cases_count = len(db.scalars(select(EvalCase.id)).all())
    if cases_count == 0:
        raise ValueError("Belum ada test case evaluasi. Tambahkan atau impor CSV terlebih dahulu.")

    k = top_k if top_k is not None else settings.retrieval_top_k
    thresh = (
        similarity_threshold
        if similarity_threshold is not None
        else settings.similarity_threshold
    )

    run = EvalRun(
        name=name.strip()[:160] or "Evaluasi RAG",
        status="queued",
        config_json={
            "gemini_model": settings.gemini_model,
            "embedding_model": settings.embedding_model,
            "top_k": k,
            "similarity_threshold": thresh,
            "chunk_size_tokens": settings.chunk_size_tokens,
            "chunk_overlap_tokens": settings.chunk_overlap_tokens,
            "use_llm_judge": use_llm_judge,
        },
        metrics_json={
            "total_cases": cases_count,
            "completed_cases": 0,
        },
        created_by=created_by,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def execute_eval_run(
    run_id: str,
    session_factory: sessionmaker | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    llm_client: LLMClientProtocol | None = None,
) -> None:
    factory = session_factory or SessionLocal
    embedder = embedding_provider or get_embedding_provider()
    llm = llm_client or get_llm_client()

    db: Session = factory()
    try:
        run = db.get(EvalRun, run_id)
        if run is None:
            return
        run.status = "running"
        run.started_at = _utcnow()
        run.error_message = None
        db.commit()

        cfg = run.config_json or {}
        top_k = int(cfg.get("top_k", get_settings().retrieval_top_k))
        threshold = float(cfg.get("similarity_threshold", get_settings().similarity_threshold))
        use_llm_judge = bool(cfg.get("use_llm_judge", True))

        cases = db.scalars(select(EvalCase).order_by(EvalCase.created_at.asc())).all()
        if not cases:
            raise ValueError("Tidak ada eval case ditemukan saat menjalankan evaluasi.")

        results: list[EvalResult] = []
        for case in cases:
            rag_res = run_rag_query(
                db=db,
                question=case.question,
                history=None,
                top_k=top_k,
                similarity_threshold=threshold,
                embedding_provider=embedder,
                llm_client=llm,
            )

            retrieved_json = [
                {
                    "chunk_id": c.chunk_id,
                    "chunk_code": c.chunk_code,
                    "document_title": c.document_title,
                    "section_title": c.section_title,
                    "page_start": c.page_start,
                    "page_end": c.page_end,
                    "similarity_score": c.similarity_score,
                }
                for c in rag_res.retrieved_chunks
            ]
            cited_json = [
                {
                    "chunk_id": c.chunk_id,
                    "chunk_code": c.chunk_code,
                    "document_title": c.document_title,
                    "section_title": c.section_title,
                    "page_start": c.page_start,
                    "page_end": c.page_end,
                    "similarity_score": c.similarity_score,
                }
                for c in rag_res.citations
            ]

            hit_at_k = None
            recall_at_k = None
            rr = None
            cit_doc_match = None
            cit_page_match = None

            if case.is_in_scope:
                hit_at_k, recall_at_k, rr = evaluate_retrieval_case(
                    retrieved_json, case.expected_document, case.expected_page
                )
                cit_doc_match, cit_page_match = evaluate_citation_case(
                    cited_json, case.expected_document, case.expected_page
                )

            llm_faith = None
            llm_rel = None
            llm_notes = None
            if use_llm_judge and not rag_res.is_out_of_scope and rag_res.final_context:
                try:
                    judgement = llm.judge_answer(
                        question=case.question,
                        context=rag_res.final_context,
                        actual_answer=rag_res.answer,
                        expected_answer=case.expected_answer,
                    )
                    llm_faith = judgement.faithfulness
                    llm_rel = judgement.relevance
                    llm_notes = judgement.notes
                except Exception as exc:
                    logger.warning("LLM judge failed for eval case %s: %s", case.id, exc)

            er = EvalResult(
                eval_run_id=run.id,
                eval_case_id=case.id,
                question_snapshot=case.question,
                expected_answer_snapshot=case.expected_answer,
                expected_document_snapshot=case.expected_document,
                expected_page_snapshot=case.expected_page,
                is_in_scope_expected=case.is_in_scope,
                predicted_in_scope=not rag_res.is_out_of_scope,
                actual_answer=rag_res.answer,
                retrieved_chunks_json=retrieved_json,
                cited_sources_json=cited_json,
                hit_at_k=hit_at_k,
                recall_at_k=recall_at_k,
                reciprocal_rank=rr,
                citation_doc_match=cit_doc_match,
                citation_page_match=cit_page_match,
                llm_faithfulness=llm_faith,
                llm_relevance=llm_rel,
                llm_judge_notes=llm_notes,
                latency_ms=rag_res.latency_ms,
                model_version=rag_res.model_version,
            )
            db.add(er)
            results.append(er)

        db.flush()
        run.metrics_json = aggregate_run_metrics(results)
        run.status = "completed"
        run.completed_at = _utcnow()
        db.commit()
    except Exception as exc:
        logger.exception("Evaluation run %s failed: %s", run_id, exc)
        db.rollback()
        try:
            run = db.get(EvalRun, run_id)
            if run is not None:
                run.status = "failed"
                run.error_message = str(exc)[:1000]
                run.completed_at = _utcnow()
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()


def recompute_run_metrics(db: Session, run_id: str) -> EvalRun | None:
    run = db.get(EvalRun, run_id)
    if run is None:
        return None
    results = db.scalars(select(EvalResult).where(EvalResult.eval_run_id == run_id)).all()
    run.metrics_json = aggregate_run_metrics(list(results))
    db.commit()
    db.refresh(run)
    return run


def submit_eval_run(run_id: str) -> None:
    _eval_executor.submit(execute_eval_run, run_id)

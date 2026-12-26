from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin, require_admin_mutation
from app.core.database import get_db
from app.core.errors import AppError
from app.evaluation.runner import create_eval_run, recompute_run_metrics, submit_eval_run
from app.models import EvalCase, EvalResult, EvalRun, User
from app.schemas.schemas import (
    EvalCaseCreate,
    EvalCasePublic,
    EvalCaseUpdate,
    EvalManualReviewRequest,
    EvalResultPublic,
    EvalRunCreate,
    EvalRunPublic,
    PaginatedResponse,
)

router = APIRouter(prefix="/api/v1/admin/eval", tags=["admin-eval"])

REQUIRED_CSV_COLUMNS = {
    "question",
    "expected_answer",
    "expected_document",
    "expected_page",
    "is_in_scope",
}


def _case_to_public(c: EvalCase) -> EvalCasePublic:
    return EvalCasePublic(
        id=c.id,
        question=c.question,
        expected_answer=c.expected_answer,
        expected_document=c.expected_document,
        expected_page=c.expected_page,
        is_in_scope=c.is_in_scope,
        notes=c.notes,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def _run_to_public(r: EvalRun) -> EvalRunPublic:
    return EvalRunPublic(
        id=r.id,
        name=r.name,
        status=r.status,
        config_json=r.config_json or {},
        metrics_json=r.metrics_json or {},
        error_message=r.error_message,
        started_at=r.started_at,
        completed_at=r.completed_at,
        created_at=r.created_at,
    )


def _result_to_public(res: EvalResult) -> EvalResultPublic:
    return EvalResultPublic(
        id=res.id,
        eval_run_id=res.eval_run_id,
        eval_case_id=res.eval_case_id,
        question_snapshot=res.question_snapshot,
        expected_answer_snapshot=res.expected_answer_snapshot,
        expected_document_snapshot=res.expected_document_snapshot,
        expected_page_snapshot=res.expected_page_snapshot,
        is_in_scope_expected=res.is_in_scope_expected,
        predicted_in_scope=res.predicted_in_scope,
        actual_answer=res.actual_answer,
        retrieved_chunks_json=res.retrieved_chunks_json or [],
        cited_sources_json=res.cited_sources_json or [],
        hit_at_k=res.hit_at_k,
        recall_at_k=res.recall_at_k,
        reciprocal_rank=res.reciprocal_rank,
        citation_doc_match=res.citation_doc_match,
        citation_page_match=res.citation_page_match,
        llm_faithfulness=res.llm_faithfulness,
        llm_relevance=res.llm_relevance,
        llm_judge_notes=res.llm_judge_notes,
        manual_faithfulness=res.manual_faithfulness,
        manual_relevance=res.manual_relevance,
        manual_review_notes=res.manual_review_notes,
        reviewed_by=res.reviewed_by,
        reviewed_at=res.reviewed_at,
        latency_ms=res.latency_ms,
        model_version=res.model_version,
        created_at=res.created_at,
    )


@router.get("/cases", response_model=PaginatedResponse[EvalCasePublic])
def list_eval_cases(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    is_in_scope: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = select(EvalCase)
    if is_in_scope is not None:
        q = q.where(EvalCase.is_in_scope.is_(is_in_scope))
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.where(EvalCase.question.ilike(like) | EvalCase.expected_document.ilike(like))

    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(
        q.order_by(EvalCase.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PaginatedResponse(
        items=[_case_to_public(c) for c in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/cases", response_model=EvalCasePublic, status_code=201)
def create_eval_case(
    body: EvalCaseCreate,
    admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    case = EvalCase(
        question=body.question.strip(),
        expected_answer=body.expected_answer.strip() if body.expected_answer else None,
        expected_document=body.expected_document.strip() if body.expected_document else None,
        expected_page=body.expected_page,
        is_in_scope=body.is_in_scope,
        notes=body.notes.strip() if body.notes else None,
        created_by=admin.id,
    )
    db.add(case)
    db.commit()
    db.refresh(case)
    return _case_to_public(case)


@router.patch("/cases/{case_id}", response_model=EvalCasePublic)
def update_eval_case(
    case_id: str,
    body: EvalCaseUpdate,
    _admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    case = db.get(EvalCase, case_id)
    if case is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Test case tidak ditemukan.")
    if body.question is not None:
        case.question = body.question.strip()
    if body.expected_answer is not None:
        case.expected_answer = body.expected_answer.strip() or None
    if body.expected_document is not None:
        case.expected_document = body.expected_document.strip() or None
    if body.expected_page is not None:
        case.expected_page = body.expected_page
    if body.is_in_scope is not None:
        case.is_in_scope = body.is_in_scope
    if body.notes is not None:
        case.notes = body.notes.strip() or None
    db.commit()
    db.refresh(case)
    return _case_to_public(case)


@router.delete("/cases/{case_id}")
def delete_eval_case(
    case_id: str,
    _admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    case = db.get(EvalCase, case_id)
    if case is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Test case tidak ditemukan.")
    db.delete(case)
    db.commit()
    return {"message": "Test case berhasil dihapus."}


@router.post("/cases/import-csv")
async def import_eval_cases_csv(
    file: UploadFile = File(...),
    admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="File impor test set harus berformat CSV (.csv).",
        )
    raw = await file.read()
    if not raw or len(raw) > 5 * 1024 * 1024:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="File CSV kosong atau melebihi batas 5 MB.",
        )

    try:
        decoded = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message="Encoding CSV harus UTF-8.",
        ) from None

    reader = csv.DictReader(io.StringIO(decoded))
    fieldnames = {f.strip() for f in (reader.fieldnames or []) if f}
    missing = REQUIRED_CSV_COLUMNS - fieldnames
    if missing:
        raise AppError(
            status_code=422,
            code="VALIDATION_ERROR",
            message=f"Kolom CSV wajib tidak lengkap: {', '.join(sorted(missing))}.",
        )

    imported = 0
    skipped = 0
    errors: list[str] = []
    for row_num, row in enumerate(reader, start=2):
        question = (row.get("question") or "").strip()
        if not question:
            skipped += 1
            errors.append(f"Baris {row_num}: kolom question kosong.")
            continue

        raw_page = (row.get("expected_page") or "").strip()
        expected_page: int | None = None
        if raw_page:
            try:
                expected_page = int(raw_page)
                if expected_page < 1:
                    raise ValueError
            except ValueError:
                skipped += 1
                errors.append(f"Baris {row_num}: expected_page tidak valid ('{raw_page}').")
                continue

        raw_scope = (row.get("is_in_scope") or "true").strip().lower()
        is_in_scope = raw_scope in {"true", "1", "yes", "ya"}

        db.add(
            EvalCase(
                question=question,
                expected_answer=(row.get("expected_answer") or "").strip() or None,
                expected_document=(row.get("expected_document") or "").strip() or None,
                expected_page=expected_page,
                is_in_scope=is_in_scope,
                notes=(row.get("notes") or "").strip() or None,
                created_by=admin.id,
            )
        )
        imported += 1

    db.commit()
    return {"imported_count": imported, "skipped_count": skipped, "errors": errors[:20]}


@router.get("/runs", response_model=PaginatedResponse[EvalRunPublic])
def list_eval_runs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    q = select(EvalRun)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(
        q.order_by(EvalRun.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PaginatedResponse(
        items=[_run_to_public(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/runs", response_model=EvalRunPublic, status_code=201)
def start_eval_run(
    body: EvalRunCreate,
    admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    try:
        run = create_eval_run(
            db=db,
            name=body.name,
            created_by=admin.id,
            top_k=body.top_k,
            similarity_threshold=body.similarity_threshold,
            use_llm_judge=body.use_llm_judge,
        )
    except ValueError as exc:
        raise AppError(status_code=422, code="VALIDATION_ERROR", message=str(exc)) from None

    submit_eval_run(run.id)
    return _run_to_public(run)


@router.get("/runs/{run_id}", response_model=EvalRunPublic)
def get_eval_run(
    run_id: str,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    run = db.get(EvalRun, run_id)
    if run is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Evaluation run tidak ditemukan.")
    return _run_to_public(run)


@router.get("/runs/{run_id}/results", response_model=PaginatedResponse[EvalResultPublic])
def list_eval_run_results(
    run_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    run = db.get(EvalRun, run_id)
    if run is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Evaluation run tidak ditemukan.")
    q = select(EvalResult).where(EvalResult.eval_run_id == run.id)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(
        q.order_by(EvalResult.created_at.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PaginatedResponse(
        items=[_result_to_public(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.patch("/results/{result_id}/review", response_model=EvalResultPublic)
def manual_review_eval_result(
    result_id: str,
    body: EvalManualReviewRequest,
    admin: User = Depends(require_admin_mutation),
    db: Session = Depends(get_db),
):
    res = db.get(EvalResult, result_id)
    if res is None:
        raise AppError(status_code=404, code="NOT_FOUND", message="Hasil evaluasi tidak ditemukan.")

    res.manual_faithfulness = round(body.manual_faithfulness, 4)
    res.manual_relevance = round(body.manual_relevance, 4)
    res.manual_review_notes = body.manual_review_notes.strip() if body.manual_review_notes else None
    res.reviewed_by = admin.id
    res.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(res)

    recompute_run_metrics(db, res.eval_run_id)
    return _result_to_public(res)

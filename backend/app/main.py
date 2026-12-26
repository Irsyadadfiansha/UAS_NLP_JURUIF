from __future__ import annotations

import logging

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.admin_documents import router as admin_documents_router
from app.api.admin_eval import router as admin_eval_router
from app.api.admin_ops import router as admin_ops_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.core.config import get_settings
from app.core.database import get_db
from app.rag.retriever import count_active_documents_and_chunks

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        docs_url="/api/v1/docs",
        openapi_url="/api/v1/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Accept"],
    )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException):
        if isinstance(exc.detail, dict) and "error" in exc.detail:
            return JSONResponse(
                status_code=exc.status_code,
                content=exc.detail,
                headers=exc.headers,
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": "HTTP_ERROR",
                    "message": str(exc.detail),
                    "details": {},
                }
            },
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Input permintaan tidak valid.",
                    "details": {"fields": exc.errors()},
                }
            },
        )

    @app.get("/api/v1/health", tags=["health"])
    def health_check(db: Session = Depends(get_db)):
        db.execute(text("SELECT 1"))
        active_docs, active_chunks = count_active_documents_and_chunks(db)
        return {
            "status": "ok",
            "database": "connected",
            "active_documents": active_docs,
            "active_chunks": active_chunks,
            "embedding_model": settings.embedding_model,
            "gemini_model": settings.gemini_model,
            "retrieval_top_k": settings.retrieval_top_k,
            "similarity_threshold": settings.similarity_threshold,
            "max_question_length": settings.max_question_length,
        }

    app.include_router(auth_router)
    app.include_router(chat_router)
    app.include_router(admin_documents_router)
    app.include_router(admin_ops_router)
    app.include_router(admin_eval_router)

    return app


app = create_app()

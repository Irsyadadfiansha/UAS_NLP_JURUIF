from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path

import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.core.rate_limit import rate_limiter
from app.core.security import hash_password
from app.main import create_app
from app.models import User
from app.rag.embeddings import set_embedding_provider
from app.rag.gemini_client import (
    LLMGenerationResult,
    LLMJudgeResult,
    set_llm_client,
)
from app.rag.prompts import OUT_OF_SCOPE_MESSAGE


class SyntheticEmbeddingProvider:
    """
    Deterministic 1024-dim normalized hashed token-bag embedder for fast offline tests.
    Produces high cosine similarity for overlapping terms and near-zero for unrelated topics.
    """

    def __init__(self, dim: int = 1024) -> None:
        self._dim = dim

    @property
    def model_name(self) -> str:
        return "synthetic-test-bge-m3"

    @property
    def dimension(self) -> int:
        return self._dim

    def _encode_one(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        tokens = re.findall(r"[a-z0-9]{2,}", text.lower())
        if not tokens:
            vec[0] = 1.0
            return vec
        for tok in tokens:
            h = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16)
            idx = h % self._dim
            vec[idx] += 1.0
            # Also hash bigrams-ish prefix for slight smoothing
            if len(tok) >= 4:
                h2 = int(hashlib.md5(tok[:4].encode("utf-8")).hexdigest(), 16)
                vec[h2 % self._dim] += 0.5
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._encode_one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode_one(text)


class SyntheticLLMClient:
    """Deterministic controllable LLM double for RAG pipeline & evaluation tests."""

    def __init__(self) -> None:
        self.generate_calls: int = 0
        self.rewrite_calls: int = 0
        self.judge_calls: int = 0
        self.force_unanswerable: bool = False
        self.inject_hallucinated_citation: bool = False

    @property
    def model_name(self) -> str:
        return "synthetic-gemini-2.5-flash"

    def rewrite_query(self, question: str, history: list[dict[str, str]]) -> str:
        self.rewrite_calls += 1
        if history and len(question.split()) <= 5:
            prev_user = next((h["content"] for h in reversed(history) if h["role"] == "user"), "")
            if prev_user:
                return f"{question} (lanjutan dari: {prev_user})"
        return question

    def generate_answer(self, question: str, context: str) -> LLMGenerationResult:
        self.generate_calls += 1
        if self.force_unanswerable:
            return LLMGenerationResult(
                answerable=False,
                answer=OUT_OF_SCOPE_MESSAGE,
                cited_chunk_ids=[],
                model_version=self.model_name,
            )
        chunk_ids = re.findall(r"\[CHUNK_ID:\s*([^|\]]+)", context)
        cited = [cid.strip() for cid in chunk_ids[:2]]
        if self.inject_hallucinated_citation:
            cited.append("DOC-FAKE9999-C9999")
        return LLMGenerationResult(
            answerable=True,
            answer=f"Berdasarkan dokumen uji yang tersedia, jawaban untuk '{question}' merujuk pada bagian terkait.",
            cited_chunk_ids=cited,
            model_version=self.model_name,
        )

    def judge_answer(
        self,
        question: str,
        context: str,
        actual_answer: str,
        expected_answer: str | None = None,
    ) -> LLMJudgeResult:
        self.judge_calls += 1
        return LLMJudgeResult(
            faithfulness=0.92,
            relevance=0.88,
            notes="Dinilai otomatis oleh model uji sintetis.",
            model_version=self.model_name,
        )


def build_synthetic_fixture_pdf(pages_text: list[str], blank_page_indices: set[int] | None = None) -> bytes:
    """
    Creates a real multi-page PDF binary strictly labeled 'FIXTURE UJI - BUKAN DOKUMEN ASLI'.
    """
    blank_set = blank_page_indices or set()
    doc = fitz.open()
    for idx, body in enumerate(pages_text):
        page = doc.new_page(width=595, height=842)
        if idx in blank_set:
            # Draw a simple rectangle (simulated scanned page without text layer)
            page.draw_rect(fitz.Rect(72, 72, 200, 120), color=(0, 0, 0))
            continue
        # Repeated header & footer for cleaner testing
        full_text = (
            "FIXTURE UJI - BUKAN DOKUMEN ASLI\n"
            "Header Berulang Dokumen Sintetis\n\n"
            f"{body}\n\n"
            f"Halaman {idx + 1}"
        )
        page.insert_textbox(fitz.Rect(50, 40, 545, 800), full_text, fontsize=11)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture()
def temp_env(tmp_path: Path, monkeypatch):
    uploads = tmp_path / "uploads"
    docs = tmp_path / "documents"
    uploads.mkdir()
    docs.mkdir()

    db_path = tmp_path / "test_juruif.db"
    db_url = f"sqlite:///{db_path.as_posix()}"

    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("UPLOADS_DIR", str(uploads))
    monkeypatch.setenv("DOCUMENTS_DIR", str(docs))
    monkeypatch.setenv("SIMILARITY_THRESHOLD", "0.35")
    monkeypatch.setenv("GUEST_CHAT_RATE_LIMIT_PER_MIN", "3")
    monkeypatch.setenv("STUDENT_CHAT_RATE_LIMIT_PER_MIN", "30")
    get_settings.cache_clear()
    rate_limiter.reset()

    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    embedder = SyntheticEmbeddingProvider()
    llm = SyntheticLLMClient()
    set_embedding_provider(embedder)
    set_llm_client(llm)

    yield {
        "engine": engine,
        "session_factory": TestingSessionLocal,
        "embedder": embedder,
        "llm": llm,
        "uploads_dir": uploads,
        "docs_dir": docs,
    }

    set_embedding_provider(None)
    set_llm_client(None)
    get_settings.cache_clear()
    engine.dispose()


@pytest.fixture()
def db_session(temp_env) -> Session:
    db = temp_env["session_factory"]()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def client(temp_env):
    app = create_app()
    TestingSessionLocal = temp_env["session_factory"]

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    # Seed admin and two student users
    db = TestingSessionLocal()
    try:
        admin = User(
            email="admin@test.local",
            nim=None,
            full_name="Admin Uji",
            password_hash=hash_password("AdminPass123!"),
            role="admin",
            is_active=True,
        )
        student_a = User(
            email="mhs1@test.local",
            nim="99000001",
            full_name="Mahasiswa Uji A",
            password_hash=hash_password("StudentPass123!"),
            role="student",
            is_active=True,
        )
        student_b = User(
            email="mhs2@test.local",
            nim="99000002",
            full_name="Mahasiswa Uji B",
            password_hash=hash_password("StudentPass123!"),
            role="student",
            is_active=True,
        )
        db.add_all([admin, student_a, student_b])
        db.commit()
    finally:
        db.close()

    with TestClient(app) as tc:
        yield tc

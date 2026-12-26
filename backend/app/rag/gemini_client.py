from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.rag.prompts import (
    EVAL_JUDGE_SYSTEM_PROMPT,
    QUERY_REWRITE_SYSTEM_PROMPT,
    RAG_SYSTEM_PROMPT,
)

logger = logging.getLogger(__name__)


class StructuredAnswerSchema(BaseModel):
    answerable: bool = Field(
        description="Bernilai true hanya jika konteks cukup menjawab pertanyaan; false jika tidak cukup."
    )
    answer: str = Field(
        description="Jawaban dalam Bahasa Indonesia berdasarkan konteks. Jika answerable=false, isi pesan penolakan standar."
    )
    cited_chunk_ids: list[str] = Field(
        default_factory=list,
        description="Daftar chunk_code persis seperti pada konteks yang dipakai untuk menjawab.",
    )


class RewrittenQuerySchema(BaseModel):
    standalone_query: str = Field(description="Pertanyaan mandiri lengkap dalam Bahasa Indonesia.")


class EvalJudgeSchema(BaseModel):
    faithfulness: float = Field(ge=0.0, le=1.0)
    relevance: float = Field(ge=0.0, le=1.0)
    notes: str = Field(default="")


@dataclass
class LLMGenerationResult:
    answerable: bool
    answer: str
    cited_chunk_ids: list[str]
    model_version: str


@dataclass
class LLMJudgeResult:
    faithfulness: float
    relevance: float
    notes: str
    model_version: str


class LLMServiceError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 503) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class LLMClientProtocol(Protocol):
    @property
    def model_name(self) -> str: ...

    def rewrite_query(self, question: str, history: list[dict[str, str]]) -> str: ...

    def generate_answer(self, question: str, context: str) -> LLMGenerationResult: ...

    def judge_answer(
        self,
        question: str,
        context: str,
        actual_answer: str,
        expected_answer: str | None = None,
    ) -> LLMJudgeResult: ...


def _classify_gemini_error(exc: Exception) -> tuple[bool, LLMServiceError]:
    """Classifies retryable vs fatal Gemini SDK errors without exposing secrets."""
    raw = str(exc)
    lower = raw.lower()
    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)

    if status_code == 429 or "429" in lower or "resource_exhausted" in lower or "quota" in lower:
        return True, LLMServiceError(
            code="RATE_LIMITED",
            message="Layanan model AI sedang mencapai batas permintaan (429). Silakan coba lagi beberapa saat.",
            status_code=429,
        )
    if (
        status_code == 503
        or "503" in lower
        or "unavailable" in lower
        or "overloaded" in lower
        or "deadline" in lower
        or "timeout" in lower
        or isinstance(exc, TimeoutError)
    ):
        return True, LLMServiceError(
            code="SERVICE_UNAVAILABLE",
            message="Layanan model AI sedang tidak tersedia atau melebihi batas waktu (503). Silakan coba lagi.",
            status_code=503,
        )
    if status_code in (401, 403) or "api key" in lower or "permission_denied" in lower:
        return False, LLMServiceError(
            code="SERVICE_UNAVAILABLE",
            message="Konfigurasi layanan model AI di server belum valid. Hubungi administrator.",
            status_code=503,
        )
    return False, LLMServiceError(
        code="SERVICE_UNAVAILABLE",
        message="Terjadi gangguan saat memproses jawaban dengan model AI. Silakan coba lagi.",
        status_code=503,
    )


class GeminiLLMClient:
    """Official Google GenAI SDK (`google-genai`) wrapper with structured output & bounded retries."""

    def __init__(self, model_name: str | None = None) -> None:
        settings = get_settings()
        self._model_name = model_name or settings.gemini_model
        self._max_retries = settings.gemini_max_retries
        self._timeout_seconds = settings.gemini_timeout_seconds
        self._client = None
        self._lock = threading.Lock()

    @property
    def model_name(self) -> str:
        return self._model_name

    def _get_client(self):
        api_key = get_settings().get_gemini_api_key()
        if not api_key or api_key == "your_gemini_api_key_here":
            raise LLMServiceError(
                code="SERVICE_UNAVAILABLE",
                message="GEMINI_API_KEY belum dikonfigurasi pada server backend.",
                status_code=503,
            )
        if self._client is None:
            with self._lock:
                if self._client is None:
                    from google import genai
                    from google.genai import types

                    http_options = types.HttpOptions(
                        timeout=int(self._timeout_seconds * 1000)
                    )
                    self._client = genai.Client(api_key=api_key, http_options=http_options)
        return self._client

    def _call_structured(self, system_instruction: str, user_content: str, schema_cls: type[BaseModel]):
        from google.genai import types

        client = self._get_client()
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=schema_cls,
            temperature=0.1,
        )

        last_err: LLMServiceError | None = None
        for attempt in range(1, self._max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=self._model_name,
                    contents=user_content,
                    config=config,
                )
                parsed = getattr(response, "parsed", None)
                if parsed is not None:
                    return parsed
                text = (getattr(response, "text", None) or "").strip()
                if text:
                    return schema_cls.model_validate_json(text)
                raise ValueError("Respons kosong dari model AI.")
            except LLMServiceError:
                raise
            except Exception as exc:
                retryable, mapped = _classify_gemini_error(exc)
                last_err = mapped
                logger.warning(
                    "Gemini call failed (attempt %d/%d, retryable=%s, code=%s)",
                    attempt,
                    self._max_retries,
                    retryable,
                    mapped.code,
                )
                if not retryable or attempt >= self._max_retries:
                    raise mapped from None
                time.sleep(min(2.0 ** (attempt - 1), 6.0))

        assert last_err is not None
        raise last_err

    def rewrite_query(self, question: str, history: list[dict[str, str]]) -> str:
        if not history:
            return question
        trimmed = history[-6:]
        history_lines = "\n".join(
            f"- {item.get('role', 'user')}: {item.get('content', '')[:400]}" for item in trimmed
        )
        prompt = (
            f"RIWAYAT PERCAKAPAN (DATA):\n{history_lines}\n\n"
            f"PERTANYAAN TERBARU (DATA):\n{question}\n\n"
            "Tuliskan ulang menjadi satu pertanyaan mandiri yang jelas."
        )
        try:
            result: RewrittenQuerySchema = self._call_structured(
                QUERY_REWRITE_SYSTEM_PROMPT, prompt, RewrittenQuerySchema
            )
            rewritten = result.standalone_query.strip()
            return rewritten or question
        except Exception as exc:
            logger.warning("Query rewrite skipped due to error (%s); using original question.", type(exc).__name__)
            return question

    def generate_answer(self, question: str, context: str) -> LLMGenerationResult:
        prompt = (
            "=== MULAI KONTEKS DOKUMEN (DATA) ===\n"
            f"{context}\n"
            "=== AKHIR KONTEKS DOKUMEN ===\n\n"
            "=== PERTANYAAN PENGGUNA (DATA) ===\n"
            f"{question}\n"
            "=== AKHIR PERTANYAAN PENGGUNA ==="
        )
        parsed: StructuredAnswerSchema = self._call_structured(
            RAG_SYSTEM_PROMPT, prompt, StructuredAnswerSchema
        )
        return LLMGenerationResult(
            answerable=bool(parsed.answerable),
            answer=parsed.answer.strip(),
            cited_chunk_ids=[c.strip() for c in parsed.cited_chunk_ids if c and c.strip()],
            model_version=self._model_name,
        )

    def judge_answer(
        self,
        question: str,
        context: str,
        actual_answer: str,
        expected_answer: str | None = None,
    ) -> LLMJudgeResult:
        expected_block = (
            f"\nJAWABAN ACUAN MANUSIA (DATA):\n{expected_answer}\n" if expected_answer else ""
        )
        prompt = (
            f"PERTANYAAN (DATA):\n{question}\n\n"
            f"KONTEKS (DATA):\n{context}\n\n"
            f"JAWABAN AKTUAL (DATA):\n{actual_answer}\n"
            f"{expected_block}"
        )
        parsed: EvalJudgeSchema = self._call_structured(
            EVAL_JUDGE_SYSTEM_PROMPT, prompt, EvalJudgeSchema
        )
        return LLMJudgeResult(
            faithfulness=round(float(parsed.faithfulness), 4),
            relevance=round(float(parsed.relevance), 4),
            notes=parsed.notes.strip(),
            model_version=self._model_name,
        )


_llm_lock = threading.Lock()
_llm_instance: LLMClientProtocol | None = None


def get_llm_client() -> LLMClientProtocol:
    global _llm_instance
    if _llm_instance is None:
        with _llm_lock:
            if _llm_instance is None:
                _llm_instance = GeminiLLMClient()
    return _llm_instance


def set_llm_client(client: LLMClientProtocol | None) -> None:
    """Allows overriding the LLM client in tests."""
    global _llm_instance
    with _llm_lock:
        _llm_instance = client

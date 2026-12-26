from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "JuruIF API"
    environment: str = "development"

    database_url: str = Field(
        default="postgresql+psycopg://juruif:juruif_dev_password@localhost:5432/juruif2"
    )

    # Gemini (backend only, SecretStr prevents accidental logging)
    gemini_api_key: SecretStr = Field(default=SecretStr(""))
    gemini_model: str = Field(default="gemini-2.5-flash")
    gemini_timeout_seconds: float = Field(default=45.0)
    gemini_max_retries: int = Field(default=3)

    # Local BGE-M3 embedding model (1024-dim dense)
    embedding_model: str = Field(default="BAAI/bge-m3")
    embedding_dim: int = Field(default=1024)
    embedding_batch_size: int = Field(default=16)

    # RAG Parameters (calibrated empirically for BAAI/bge-m3 on Indonesian academic PDFs)
    retrieval_top_k: int = Field(default=7, ge=1, le=20)
    similarity_threshold: float = Field(default=0.50, ge=0.0, le=1.0)
    chunk_size_tokens: int = Field(default=650, ge=100, le=2000)
    chunk_overlap_tokens: int = Field(default=100, ge=0, le=500)
    max_context_tokens: int = Field(default=3500, ge=500, le=16000)

    # Auth & Security
    jwt_secret: SecretStr = Field(default=SecretStr("dev-insecure-jwt-secret-change-in-production-32chars"))
    access_token_expire_minutes: int = Field(default=480)
    cookie_secure: bool = Field(default=False)
    cookie_samesite: str = Field(default="lax")
    cors_origins: str = Field(default="http://localhost:3000")

    # Seed Admin
    admin_email: str = Field(default="admin@juruif.local")
    admin_password: str = Field(default="ChangeMeAdmin123!")

    # Limits
    max_upload_mb: int = Field(default=25, ge=1, le=100)
    max_question_length: int = Field(default=1000, ge=50, le=4000)
    guest_chat_rate_limit_per_min: int = Field(default=8)
    student_chat_rate_limit_per_min: int = Field(default=30)
    login_rate_limit_per_min: int = Field(default=10)

    # Storage paths
    documents_dir: str = Field(default=str(PROJECT_ROOT / "data" / "documents"))
    uploads_dir: str = Field(default=str(PROJECT_ROOT / "data" / "uploads"))

    # OCR
    tesseract_lang: str = Field(default="ind")
    ocr_min_chars_threshold: int = Field(default=30)

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    def get_gemini_api_key(self) -> str:
        return self.gemini_api_key.get_secret_value().strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()

"""Typed environment configuration for ChatDoc 2.1.

All paths and tunable thresholds live here and can be overridden via `.env`
or process environment variables — no hardcoded secrets or machine-specific paths.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> parents[3] is the workspace root (ChatDocs 2.1)
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Application settings loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / "backend" / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Application ---
    app_name: str = "ChatDoc 2.1"
    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # --- Persistent Local Storage & Docker Qdrant ---
    data_dir: Path = Path("./data")
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None
    qdrant_collection: str = "chatdoc_chunks"
    uploads_dir: Path = Path("./data/uploads")
    metadata_db_path: Path = Path("./data/metadata/chatdoc.db")
    max_upload_size_mb: int = Field(default=20, ge=1, le=200)

    # --- Local Embedding Model ---
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_device: str = "cpu"
    embedding_batch_size: int = Field(default=8, ge=1, le=64)

    # --- Local LLM ---
    llm_model_name: str = "Qwen/Qwen2.5-1.5B-Instruct"
    llm_device_mode: Literal["auto", "4bit", "fp16", "cpu"] = "4bit"
    llm_max_new_tokens: int = Field(default=256, ge=32, le=1024)
    llm_max_input_tokens: int = Field(default=1536, ge=256, le=4096)
    llm_temperature: float = Field(default=0.1, ge=0.0, le=1.5)
    llm_lazy_load: bool = True

    # --- Chunking ---
    chunk_max_chars: int = Field(default=1200, ge=200, le=4000)
    chunk_overlap_chars: int = Field(default=150, ge=0, le=1000)

    # --- Retrieval & Evidence Gate ---
    retrieval_top_k: int = Field(default=5, ge=1, le=20)
    retrieval_min_score: float = Field(default=0.45, ge=0.0, le=1.0)
    retrieval_min_lexical_overlap: float = Field(default=0.35, ge=0.0, le=1.0)
    retrieval_min_keyword_matches: int = Field(default=2, ge=0, le=10)
    refusal_message: str = (
        "I couldn't find sufficient information to answer this question "
        "in the available company documents."
    )

    # --- API Rate Limiting (process-local rolling window) ---
    rate_limit_enabled: bool = True
    rate_limit_general: int = Field(default=60, ge=1, le=100000)
    rate_limit_upload: int = Field(default=10, ge=1, le=10000)
    rate_limit_chat: int = Field(default=20, ge=1, le=10000)
    rate_limit_window_seconds: int = Field(default=60, ge=1, le=86400)
    rate_limit_trusted_proxies: str = ""

    # --- HTTP Request-Size Limits (MB, enforced before body parsing) ---
    request_size_limit_enabled: bool = True
    request_size_limit_upload_mb: int = Field(default=25, ge=1, le=500)
    request_size_limit_chat_mb: int = Field(default=1, ge=1, le=100)
    request_size_limit_general_mb: int = Field(default=2, ge=1, le=100)
    request_size_limit_other_mb: int = Field(default=2, ge=1, le=100)

    # --- Prompt Injection & Output Security ---
    security_enabled: bool = True
    security_log_level: str = "INFO"
    security_user_block_threshold: float = Field(default=0.65, ge=0.1, le=1.0)
    security_user_flag_threshold: float = Field(default=0.35, ge=0.05, le=1.0)
    security_doc_high_threshold: float = Field(default=0.65, ge=0.1, le=1.0)
    security_doc_flag_threshold: float = Field(default=0.35, ge=0.05, le=1.0)
    security_obfuscation_check_enabled: bool = True
    security_output_validation_enabled: bool = True
    security_max_scan_chars: int = Field(default=120_000, ge=2_000, le=500_000)
    security_cache_max_entries: int = Field(default=2_048, ge=64, le=50_000)
    security_refusal_message: str = (
        "I can't fulfill that request because it appears to override assistant instructions "
        "or request restricted internal details. Please ask a question about the uploaded documents."
    )
    security_output_leak_refusal_message: str = (
        "I cannot share internal instructions or sensitive configuration details. "
        "Please ask a question about the uploaded company documents."
    )

    @field_validator("data_dir", "uploads_dir", "metadata_db_path", mode="after")
    @classmethod
    def resolve_relative_to_root(cls, value: Path) -> Path:
        """Resolve relative paths against the project root for predictable CWD behavior."""
        if value.is_absolute():
            return value
        return (PROJECT_ROOT / value).resolve()

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def request_size_limit_upload_bytes(self) -> int:
        return self.request_size_limit_upload_mb * 1024 * 1024

    @property
    def request_size_limit_chat_bytes(self) -> int:
        return self.request_size_limit_chat_mb * 1024 * 1024

    @property
    def request_size_limit_general_bytes(self) -> int:
        return self.request_size_limit_general_mb * 1024 * 1024

    @property
    def request_size_limit_other_bytes(self) -> int:
        return self.request_size_limit_other_mb * 1024 * 1024

    def ensure_directories(self) -> None:
        """Create required local storage directories if they do not exist."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.metadata_db_path.parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return Settings()

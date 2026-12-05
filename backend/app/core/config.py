"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Dict, List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized configuration supporting local SQLite and Docker Postgres modes."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "VeriDesk AI"
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"
    API_V1_PREFIX: str = "/api/v1"

    # Dual-mode database URL (defaults to zero-install SQLite locally)
    DATABASE_URL: str = "sqlite+aiosqlite:///./veridesk_dev.db"

    # Auth
    JWT_SECRET_KEY: str = "veridesk-dev-only-secret-key-change-in-production-32chars"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 720

    # CORS
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000"

    # AI Provider
    AI_PROVIDER_MODE: str = "mock"  # "mock" | "gemini"
    GEMINI_API_KEY: str = ""
    GEMINI_BASELINE_MODEL: str = "gemini-2.5-flash"
    GEMINI_CANDIDATE_MODEL: str = "gemini-2.5-flash-lite"
    GEMINI_EMBEDDING_MODEL: str = "text-embedding-004"
    GEMINI_TIMEOUT_SECONDS: float = 30.0
    GEMINI_MAX_RETRIES: int = 3
    GEMINI_FALLBACK_MODEL: str = "gemini-2.5-flash-lite"
    EMBEDDING_DIMENSION: int = 768

    # RAG & Worker
    RAG_TOP_K: int = 6
    RAG_MIN_EVIDENCE_SCORE: float = 0.22
    WORKER_POLL_INTERVAL_SECONDS: float = 1.0
    WORKER_LOCK_TTL_SECONDS: int = 120
    SEED_KB_DIR: str = str(Path(__file__).resolve().parents[3] / "data" / "seed_kb")

    # Model pricing per 1M tokens (USD) for deterministic FinOps cost attribution
    MODEL_PRICING_USD: Dict[str, Dict[str, float]] = Field(
        default_factory=lambda: {
            "gemini-2.5-flash": {"input_per_1m": 0.15, "output_per_1m": 0.60},
            "gemini-2.5-flash-lite": {"input_per_1m": 0.05, "output_per_1m": 0.20},
            "text-embedding-004": {"input_per_1m": 0.02, "output_per_1m": 0.0},
            "mock-gemini-2.5-flash": {"input_per_1m": 0.15, "output_per_1m": 0.60},
            "mock-gemini-2.5-flash-lite": {"input_per_1m": 0.05, "output_per_1m": 0.20},
        }
    )

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    @property
    def is_postgres(self) -> bool:
        return self.DATABASE_URL.startswith("postgresql")

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def sync_database_url(self) -> str:
        """Convert async URL to sync driver URL for Alembic offline/online migrations."""
        if "+aiosqlite" in self.DATABASE_URL:
            return self.DATABASE_URL.replace("+aiosqlite", "")
        if "+asyncpg" in self.DATABASE_URL:
            return self.DATABASE_URL.replace("+asyncpg", "+psycopg2")
        return self.DATABASE_URL


@lru_cache
def get_settings() -> Settings:
    return Settings()

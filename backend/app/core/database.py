"""Dual-mode async SQLAlchemy database engine and session factory."""

from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base declarative class for all ORM models."""


def _configure_sqlite_pragmas(engine: AsyncEngine) -> None:
    """Enable WAL mode and foreign keys on SQLite for concurrent API + worker safety."""

    @event.listens_for(engine.sync_engine, "connect")
    def set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=30000;")
        cursor.close()


def build_engine(database_url: str | None = None) -> AsyncEngine:
    """Create an async SQLAlchemy engine configured for SQLite or PostgreSQL."""
    settings = get_settings()
    url = database_url or settings.DATABASE_URL
    is_sqlite = url.startswith("sqlite")

    kwargs: dict[str, Any] = {
        "echo": False,
        "future": True,
    }
    if is_sqlite:
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30.0}
    else:
        kwargs["pool_pre_ping"] = True
        kwargs["pool_size"] = 10
        kwargs["max_overflow"] = 20

    async_engine = create_async_engine(url, **kwargs)
    if is_sqlite:
        _configure_sqlite_pragmas(async_engine)
    return async_engine


engine = build_engine()
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async SQLAlchemy session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def ensure_postgres_extensions(target_engine: AsyncEngine | None = None) -> None:
    """Ensure pgvector extension exists when connected to PostgreSQL."""
    target = target_engine or engine
    if str(target.url).startswith("postgresql"):
        async with target.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))

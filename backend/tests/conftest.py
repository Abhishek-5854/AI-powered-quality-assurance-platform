"""Shared pytest fixtures for isolated dual-mode SQLite test databases and HTTP clients."""

from collections.abc import AsyncGenerator, Generator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import models  # noqa: F401
from app.core.config import get_settings
from app.core.database import Base, build_engine, get_db
from app.main import app as fastapi_app


@pytest.fixture(autouse=True)
def _force_mock_ai_mode(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Ensure automated tests always run deterministically in mock AI mode regardless of .env."""
    monkeypatch.setenv("AI_PROVIDER_MODE", "mock")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
async def db_session(tmp_path: Path) -> AsyncGenerator[AsyncSession, None]:
    """Create a fresh SQLite test database per test."""
    db_file = tmp_path / "test_veridesk.db"
    engine = build_engine(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    async with session_factory() as session:
        yield session

    await engine.dispose()


@pytest.fixture()
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """Provide an AsyncClient wired to the isolated test DB session."""

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    fastapi_app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client
    fastapi_app.dependency_overrides.clear()

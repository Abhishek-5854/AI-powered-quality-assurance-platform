"""VeriDesk AI FastAPI application entrypoint."""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import Base, engine, ensure_postgres_extensions, get_db

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize Postgres extensions or local SQLite schema cleanly on startup."""
    await ensure_postgres_extensions(engine)
    if settings.is_sqlite:
        # Ensure all tables exist in zero-install local SQLite mode
        import app.models  # noqa: F401

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    description="Multi-tenant AI Customer Support Quality & Compliance Platform",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["system"])
async def health_check(db: AsyncSession = Depends(get_db)) -> dict:
    """Verify API readiness, database connectivity, and active storage/AI modes."""
    await db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "db_dialect": "sqlite" if settings.is_sqlite else "postgresql",
        "ai_provider_mode": settings.AI_PROVIDER_MODE,
    }

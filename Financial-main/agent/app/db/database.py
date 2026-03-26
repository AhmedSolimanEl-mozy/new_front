"""Async SQLAlchemy engine, session factory, and DB lifecycle.

Uses asyncpg as the async driver for PostgreSQL.
Initialises the pgvector extension and creates all ORM tables on startup.
"""

from __future__ import annotations

import logging
import os

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy import text

logger = logging.getLogger(__name__)

# ─── Build the async DATABASE_URL ────────────────────────────────────

_PG_USER = os.getenv("POSTGRES_USER", "raguser")
_PG_PASS = os.getenv("POSTGRES_PASSWORD", "ragpass123")
_PG_HOST = os.getenv("POSTGRES_HOST", "postgres")
_PG_PORT = os.getenv("POSTGRES_PORT", "5432")
_PG_DB = os.getenv("POSTGRES_DB", "raguser")

DATABASE_URL = (
    f"postgresql+asyncpg://{_PG_USER}:{_PG_PASS}@{_PG_HOST}:{_PG_PORT}/{_PG_DB}"
)

# ─── Engine & Session Factory ────────────────────────────────────────

async_engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True,
)

AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


# ─── FastAPI Dependency ──────────────────────────────────────────────


async def get_db() -> AsyncSession:  # type: ignore[misc]
    """Yield an async DB session; auto-closes on exit."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


# ─── Startup Initialisation ─────────────────────────────────────────


async def init_db() -> None:
    """Create pgvector extension and all ORM tables.

    Safe to call repeatedly — uses IF NOT EXISTS semantics.
    """
    from .models import Base  # local import to avoid circular deps

    async with async_engine.begin() as conn:
        # Enable pgvector extension
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        logger.info("✅ pgvector extension ensured.")

        # Create all tables
        await conn.run_sync(Base.metadata.create_all)
        logger.info("✅ All database tables created / verified.")

"""Database engine, session factory, and FastAPI dependency.

Phase 1 P1.2.

Provides:
  - ``get_engine()``        — lazy async engine factory (created once).
  - ``get_async_session()`` — async session factory.
  - ``get_db()``            — FastAPI dependency: yields a session per request.
  - ``init_db()``           — startup: verify connectivity.
  - ``close_db()``          — shutdown: dispose pool.

The engine is created lazily (on first call to get_engine()) so that
importing this module in tests without a running DB does not raise.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, Coroutine
from typing import TypeVar

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

logger = logging.getLogger(__name__)

# Module-level singletons — created lazily on first use.
_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None

_T = TypeVar("_T")


def get_engine() -> AsyncEngine:
    """Return (or create) the shared async engine.

    Safe to call multiple times — returns the same instance.
    """
    global _engine  # noqa: PLW0603

    if _engine is None:
        from src.config.settings import get_settings  # avoid circular at top level

        s = get_settings()
        _engine = create_async_engine(
            s.database_url_async,
            pool_size=s.database_pool_size,
            max_overflow=s.database_max_overflow,
            pool_recycle=s.database_pool_recycle,
            pool_pre_ping=s.database_pool_pre_ping,
            echo=s.is_local,
            future=True,
        )
    return _engine


def get_async_session() -> async_sessionmaker[AsyncSession]:
    """Return (or create) the shared session factory."""
    global _session_factory  # noqa: PLW0603

    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
            autocommit=False,
        )
    return _session_factory


def get_sync_engine():
    """Return a sync SQLAlchemy engine — for Alembic migrations only.

    Uses NullPool to prevent connection leaks when Alembic runs in a
    subprocess or CLI context.
    """
    from sqlalchemy import create_engine  # noqa: PLC0415

    from src.config.settings import get_settings  # noqa: PLC0415

    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        echo=False,
        poolclass=NullPool,
    )


# ── FastAPI dependency ─────────────────────────────────────────────────────────


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async DB session; commit on success, rollback on error.

    Usage::

        @router.get("/example")
        async def example(db: AsyncSession = Depends(get_db)):
            result = await db.execute(select(AnimeMetadata))
    """
    async with get_async_session()() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


# ── Lifecycle helpers ─────────────────────────────────────────────────────────


async def init_db() -> None:
    """Verify the async engine can reach the database.

    Called from the FastAPI lifespan on startup.
    Raises if the DB is unreachable so the process fails fast.
    """
    engine = get_engine()
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    from src.config.settings import get_settings

    s = get_settings()
    logger.info("database_connected", extra={"pool_size": s.database_pool_size})


async def close_db() -> None:
    """Dispose the async connection pool gracefully on shutdown."""
    global _engine, _session_factory  # noqa: PLW0603

    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None
        logger.info("database_pool_closed")


def run_isolated(coro: Coroutine[object, object, _T]) -> _T:
    """Run *coro* in a fresh event loop, disposing the DB engine before that
    loop closes — the entry point every Celery task should use instead of a
    bare ``asyncio.run(...)`` for any coroutine that touches the database.

    Celery tasks each get their own fresh event loop (one ``asyncio.run``
    per task invocation), but `get_engine()`'s pooled asyncpg connections
    are bound to whichever loop first created them. Since `get_engine()` is
    a module-level singleton reused across every task in a worker process,
    a *later* task's new loop would silently reuse connections tied to an
    *earlier*, now-closed loop — and nothing can run their async cleanup
    once that loop is gone, so they never roll back or return to Postgres.
    Found live: a single test session leaked 194 stray `idle in
    transaction` connections this way, closing in on Postgres's own
    `max_connections`. Disposing here — while this call's own loop is
    still alive — closes them properly, and `close_db()` resets the
    singleton so the *next* task call lazily builds a fresh engine bound
    to its own loop instead of touching a dead one.
    """

    async def _wrapped() -> _T:
        try:
            return await coro
        finally:
            await close_db()

    return asyncio.run(_wrapped())

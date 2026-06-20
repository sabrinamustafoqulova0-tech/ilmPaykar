"""
Database configuration and session management.
"""

from contextlib import contextmanager

from sqlalchemy import create_engine, event, Enum as SAEnum
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, sessionmaker, Session
from sqlmodel import SQLModel

from app.core.config import settings

# Force all SQLAlchemy Enum columns to use VARCHAR instead of PostgreSQL native enum types.
# This prevents "type X does not exist" errors when migrations create columns as VARCHAR.
_original_enum_init = SAEnum.__init__

def _patched_enum_init(self, *enums, **kw):
    kw.setdefault('native_enum', False)
    kw.setdefault('create_constraint', False)
    _original_enum_init(self, *enums, **kw)

SAEnum.__init__ = _patched_enum_init


# Async engine for FastAPI
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DATABASE_ECHO,
    future=True,
    pool_pre_ping=True,
    pool_size=3,      # Уменьшено для экономии памяти
    max_overflow=5,   # Уменьшено для экономии памяти
    pool_recycle=3600, # Закрывать соединения через час
)

async_session_maker = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_session() -> AsyncSession:
    """Dependency for getting async database session."""
    async with async_session_maker() as session:
        try:
            yield session
        finally:
            await session.close()


# Alias for backward compatibility
get_db = get_session


async def init_db():
    """Initialize database tables."""
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)


async def close_db():
    """Close database connections."""
    await engine.dispose()


async def check_db_health() -> tuple[bool, float | None, str | None]:
    """
    Check database health.

    Returns:
        Tuple of (is_healthy, latency_ms, error_message)
    """
    import time
    import logging
    from sqlalchemy import text

    try:
        async with async_session_maker() as session:
            start = time.perf_counter()
            await session.execute(text("SELECT 1"))
            latency = (time.perf_counter() - start) * 1000
            return True, round(latency, 2), None
    except Exception as e:
        logging.getLogger(__name__).error(f"Database health check failed: {e}")
        return False, None, str(e)


# ============ Sync Session for Celery Tasks ============

# Convert async URL to sync URL (postgresql+asyncpg -> postgresql)
_sync_database_url = settings.DATABASE_URL.replace("+asyncpg", "").replace("postgresql://", "postgresql+psycopg2://")

sync_engine = create_engine(
    _sync_database_url,
    pool_pre_ping=True,
    pool_size=3,      # Уменьшено для экономии памяти
    max_overflow=5,   # Уменьшено для экономии памяти
    pool_recycle=3600,
)

SyncSessionLocal = sessionmaker(
    bind=sync_engine,
    class_=Session,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


@contextmanager
def get_sync_session():
    """Context manager for synchronous database session (for Celery tasks)."""
    session = SyncSessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

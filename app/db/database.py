import asyncio
import time
from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional
from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker, AsyncEngine
from app.core.config import settings
from app.core.logging import logger
from app.core.metrics import (
    DB_CONNECTION_ACQUISITION_SECONDS,
    DB_POOL_IN_USE,
    DB_POOL_OVERFLOW,
    DB_POOL_EXHAUSTION_TOTAL
)
from app.db.models import Base

_engine: Optional[AsyncEngine] = None
_sessionmaker: Optional[async_sessionmaker] = None
_current_db_url: Optional[str] = None
_engine_loop: Optional[asyncio.AbstractEventLoop] = None

def get_engine() -> AsyncEngine:
    global _engine, _sessionmaker, _current_db_url, _engine_loop
    target_url = settings.DATABASE_URL
    try:
        current_loop = asyncio.get_running_loop()
    except RuntimeError:
        current_loop = None

    if _engine is None or _current_db_url != target_url or _engine_loop != current_loop:
        _current_db_url = target_url
        _engine_loop = current_loop
        
        # Configure engine options
        engine_kwargs = {
            "echo": settings.DB_ECHO,
            "pool_pre_ping": True,
        }
        if not target_url.startswith("sqlite"):
            engine_kwargs.update({
                "pool_size": settings.DB_POOL_SIZE,
                "max_overflow": settings.DB_MAX_OVERFLOW,
                "pool_timeout": settings.DB_POOL_TIMEOUT,
            })

        _engine = create_async_engine(target_url, **engine_kwargs)
        
        # Attach pool listeners if supported by pool implementation
        sync_pool = getattr(_engine.sync_engine, "pool", None)
        if sync_pool and hasattr(sync_pool, "checkedout"):
            @event.listens_for(sync_pool, "checkout")
            def on_pool_checkout(dbapi_con, con_record, con_proxy):
                mode = settings.IMPLEMENTATION_MODE
                checked_out = sync_pool.checkedout()
                DB_POOL_IN_USE.labels(mode=mode).set(checked_out)
                DB_POOL_OVERFLOW.labels(mode=mode).set(sync_pool.overflow() if hasattr(sync_pool, "overflow") else 0)

            @event.listens_for(sync_pool, "checkin")
            def on_pool_checkin(dbapi_con, con_record):
                mode = settings.IMPLEMENTATION_MODE
                checked_out = max(0, sync_pool.checkedout() - 1)
                DB_POOL_IN_USE.labels(mode=mode).set(checked_out)
                DB_POOL_OVERFLOW.labels(mode=mode).set(sync_pool.overflow() if hasattr(sync_pool, "overflow") else 0)

        _sessionmaker = async_sessionmaker(
            bind=_engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False
        )
    return _engine

def get_sessionmaker() -> async_sessionmaker:
    get_engine()
    return _sessionmaker

async def init_db():
    """Initializes schema and tables in the database."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database schema synchronized successfully", extra={"event": "db_init_completed"})

async def dispose_engine():
    global _engine, _sessionmaker, _current_db_url, _engine_loop
    if _engine:
        await _engine.dispose()
        _engine = None
        _sessionmaker = None
        _current_db_url = None
        _engine_loop = None

def get_pool_status() -> dict:
    """Returns the current pool metrics for health checks and diagnostic logging."""
    engine = get_engine()
    sync_pool = getattr(engine.sync_engine, "pool", None)
    if sync_pool and hasattr(sync_pool, "checkedout"):
        return {
            "size": settings.DB_POOL_SIZE,
            "checked_out": sync_pool.checkedout(),
            "checked_in": sync_pool.checkedin() if hasattr(sync_pool, "checkedin") else 0,
            "overflow": sync_pool.overflow() if hasattr(sync_pool, "overflow") else 0,
            "timeout": settings.DB_POOL_TIMEOUT,
        }
    return {
        "size": settings.DB_POOL_SIZE,
        "checked_out": 0,
        "checked_in": 0,
        "overflow": 0,
        "timeout": settings.DB_POOL_TIMEOUT,
    }

@asynccontextmanager
async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Acquires an async database session while precisely measuring
    connection acquisition latency and logging pool lifecycle events.
    """
    mode = settings.IMPLEMENTATION_MODE
    acq_start = time.perf_counter()
    sessionmaker = get_sessionmaker()

    logger.debug(
        f"Requesting database connection from pool",
        extra={"event": "db_connection_acquisition_started", "pool": get_pool_status()}
    )

    try:
        session = sessionmaker()
        # Force immediate connection checkout to measure exact pool wait time
        await session.connection()
        acq_duration = time.perf_counter() - acq_start
        acq_ms = round(acq_duration * 1000.0, 2)

        DB_CONNECTION_ACQUISITION_SECONDS.labels(mode=mode).observe(acq_duration)
        logger.debug(
            f"Database connection acquired in {acq_ms}ms",
            extra={"event": "db_connection_acquired", "duration_ms": acq_ms, "pool": get_pool_status()}
        )
    except Exception as exc:
        acq_duration = time.perf_counter() - acq_start
        DB_CONNECTION_ACQUISITION_SECONDS.labels(mode=mode).observe(acq_duration)
        DB_POOL_EXHAUSTION_TOTAL.labels(mode=mode).inc()
        logger.error(
            f"Database connection acquisition FAILED after {round(acq_duration*1000.0, 2)}ms: {str(exc)}",
            exc_info=True,
            extra={
                "event": "db_connection_acquisition_failed",
                "duration_ms": round(acq_duration * 1000.0, 2),
                "pool": get_pool_status(),
                "error_type": exc.__class__.__name__
            }
        )
        raise

    try:
        yield session
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()

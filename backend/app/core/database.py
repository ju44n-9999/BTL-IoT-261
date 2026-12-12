from contextlib import asynccontextmanager
import asyncio
from collections.abc import AsyncIterator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None
# SQLite tests share one connection. Overlapping sessions can roll back each
# other's writes, so HTTP requests take this lock only on SQLite.
_sqlite_request_lock = asyncio.Lock()


def _build_engine(url: str) -> AsyncEngine:
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["poolclass"] = StaticPool
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_async_engine(url, **kwargs)
    _enable_sqlite_fks(engine)
    return engine


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = _build_engine(get_settings().database_url)
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _sessionmaker
    if _sessionmaker is None:
        _sessionmaker = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _sessionmaker


def _enable_sqlite_fks(engine: AsyncEngine) -> None:
    if not str(engine.url).startswith("sqlite"):
        return

    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def set_engine(engine: AsyncEngine) -> None:
    global _engine, _sessionmaker, _sqlite_request_lock
    _enable_sqlite_fks(engine)
    _engine = engine
    _sessionmaker = async_sessionmaker(engine, expire_on_commit=False)
    # Test engines can run on separate event loops; do not reuse a bound lock.
    _sqlite_request_lock = asyncio.Lock()


async def reset_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None


@asynccontextmanager
async def sqlite_write_guard():
    hold_lock = get_engine().dialect.name == "sqlite"
    if hold_lock:
        await _sqlite_request_lock.acquire()
    try:
        yield
    finally:
        if hold_lock:
            _sqlite_request_lock.release()


async def get_db() -> AsyncIterator[AsyncSession]:
    maker = get_sessionmaker()
    async with sqlite_write_guard():
        async with maker() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

from __future__ import annotations

import asyncio
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Protocol

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import OperationalError, ProgrammingError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.models import RateLimitBucket, RateLimitEntry


class RateLimiterProtocol(Protocol):
    async def acquire(self, key_id: str) -> float: ...

    def reset(self) -> None: ...


class KeyedSlidingWindowRateLimiter:
    """Shared async per-API-key rate limiter enforcing TMS requests-per-minute limits."""

    def __init__(self, max_requests: int = 28, window_seconds: float = 60.0) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._global_lock = asyncio.Lock()

    async def _get_lock(self, key_id: str) -> asyncio.Lock:
        async with self._global_lock:
            if key_id not in self._locks:
                self._locks[key_id] = asyncio.Lock()
                self._buckets[key_id] = deque()
            return self._locks[key_id]

    async def acquire(self, key_id: str) -> float:
        """Wait until a request slot is available for key_id. Returns wait duration in seconds."""
        lock = await self._get_lock(key_id)
        total_wait = 0.0
        while True:
            async with lock:
                now = time.monotonic()
                bucket = self._buckets[key_id]
                cutoff = now - self.window_seconds
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                if len(bucket) < self.max_requests:
                    bucket.append(now)
                    return total_wait
                sleep_for = max(0.05, (bucket[0] + self.window_seconds) - now)
            await asyncio.sleep(sleep_for)
            total_wait += sleep_for

    def reset(self) -> None:
        self._buckets.clear()


def _is_missing_table_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "no such table" in msg
        or "does not exist" in msg
        or "undefinedtable" in msg
        or "undefined_table" in msg
    )


def _is_sqlite_lock_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "database is locked" in msg or "database table is locked" in msg or "busy" in msg


class DatabaseSlidingWindowRateLimiter:
    """
    PostgreSQL/SQLite-backed sliding-window rate limiter coordinating outbound TMS calls
    across API and Worker processes. Falls back cleanly to in-memory limiting when DB tables
    have not been initialized (e.g. isolated unit tests).
    """

    def __init__(
        self,
        max_requests: int = 28,
        window_seconds: float = 60.0,
        session_factory: sessionmaker[Session] | None = None,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._session_factory = session_factory
        self._fallback = KeyedSlidingWindowRateLimiter(
            max_requests=max_requests,
            window_seconds=window_seconds,
        )
        self._locks: dict[str, asyncio.Lock] = {}
        self._global_lock = asyncio.Lock()

    def _resolve_session_factory(self) -> sessionmaker[Session]:
        if self._session_factory is not None:
            return self._session_factory
        from app.db.session import get_session_factory

        return get_session_factory()

    async def _get_lock(self, key_id: str) -> asyncio.Lock:
        async with self._global_lock:
            if key_id not in self._locks:
                self._locks[key_id] = asyncio.Lock()
            return self._locks[key_id]

    def _try_acquire_sync(self, key_id: str) -> tuple[bool | None, float]:
        factory = self._resolve_session_factory()
        max_lock_retries = 8

        for lock_attempt in range(max_lock_retries):
            session = factory()
            try:
                now = datetime.now(timezone.utc)
                cutoff = now - timedelta(seconds=self.window_seconds)
                dialect = session.bind.dialect.name if session.bind is not None else ""

                if dialect == "postgresql":
                    session.execute(
                        pg_insert(RateLimitBucket)
                        .values(key_id=key_id, updated_at=now)
                        .on_conflict_do_nothing(index_elements=["key_id"])
                    )
                    session.execute(
                        select(RateLimitBucket.key_id)
                        .where(RateLimitBucket.key_id == key_id)
                        .with_for_update()
                    ).scalar_one()
                elif dialect == "sqlite":
                    # Upsert first so SQLite acquires an immediate write lock at transaction start
                    session.execute(
                        sqlite_insert(RateLimitBucket)
                        .values(key_id=key_id, updated_at=now)
                        .on_conflict_do_update(
                            index_elements=["key_id"],
                            set_={"updated_at": now},
                        )
                    )
                else:
                    bucket = session.execute(
                        select(RateLimitBucket).where(RateLimitBucket.key_id == key_id)
                    ).scalar_one_or_none()
                    if bucket is None:
                        session.add(RateLimitBucket(key_id=key_id, updated_at=now))
                    else:
                        bucket.updated_at = now
                    session.flush()

                session.execute(
                    delete(RateLimitEntry).where(
                        RateLimitEntry.key_id == key_id,
                        RateLimitEntry.acquired_at <= cutoff,
                    )
                )
                count = (
                    session.scalar(
                        select(func.count(RateLimitEntry.id)).where(RateLimitEntry.key_id == key_id)
                    )
                    or 0
                )

                if count < self.max_requests:
                    session.add(RateLimitEntry(key_id=key_id, acquired_at=now))
                    session.commit()
                    return True, 0.0

                earliest = session.scalar(
                    select(func.min(RateLimitEntry.acquired_at)).where(RateLimitEntry.key_id == key_id)
                )
                session.commit()

                if earliest is None:
                    return False, 0.05
                if earliest.tzinfo is None:
                    earliest = earliest.replace(tzinfo=timezone.utc)
                sleep_for = max(
                    0.05,
                    (earliest + timedelta(seconds=self.window_seconds) - now).total_seconds(),
                )
                return False, sleep_for

            except (OperationalError, ProgrammingError) as exc:
                session.rollback()
                if _is_missing_table_error(exc):
                    return None, 0.0
                if _is_sqlite_lock_error(exc) and lock_attempt < max_lock_retries - 1:
                    time.sleep(0.02 * (lock_attempt + 1))
                    continue
                raise
            except SQLAlchemyError:
                session.rollback()
                raise
            finally:
                session.close()

        return False, 0.05

    async def acquire(self, key_id: str) -> float:
        """Wait until a request slot is available for key_id across processes."""
        lock = await self._get_lock(key_id)
        total_wait = 0.0
        while True:
            async with lock:
                acquired, sleep_for = await asyncio.to_thread(self._try_acquire_sync, key_id)
                if acquired is None:
                    break
                if acquired:
                    return total_wait
            await asyncio.sleep(sleep_for)
            total_wait += sleep_for

        return total_wait + await self._fallback.acquire(key_id)

    def reset(self) -> None:
        self._fallback.reset()
        try:
            factory = self._resolve_session_factory()
        except Exception:
            return
        session = factory()
        try:
            session.execute(delete(RateLimitEntry))
            session.commit()
        except SQLAlchemyError:
            session.rollback()
        finally:
            session.close()


_shared_limiter: RateLimiterProtocol | None = None


def reset_shared_rate_limiter() -> None:
    global _shared_limiter
    if _shared_limiter is not None:
        _shared_limiter.reset()
    _shared_limiter = None


def _is_in_memory_sqlite_url(url: object) -> bool:
    """Detect in-memory SQLite URLs across both SQLAlchemy 2.0 and 2.1."""
    if hasattr(url, "get_backend_name") and hasattr(url, "database"):
        backend = str(url.get_backend_name()).lower()
        database = getattr(url, "database", None)
        query = getattr(url, "query", None) or {}
        if backend == "sqlite" and (
            database in (None, "", ":memory:") or query.get("mode") == "memory"
        ):
            return True
    raw = str(url).strip().lower()
    return raw in ("sqlite://", "sqlite:///:memory:") or ":memory:" in raw or "mode=memory" in raw


def get_shared_rate_limiter(max_requests: int | None = None) -> RateLimiterProtocol:
    global _shared_limiter
    settings = get_settings()
    rpm = max_requests or settings.tms_rate_limit_rpm
    if _shared_limiter is None:
        backend = settings.rate_limiter_backend
        if backend == "memory":
            _shared_limiter = KeyedSlidingWindowRateLimiter(max_requests=rpm)
        elif backend == "database":
            _shared_limiter = DatabaseSlidingWindowRateLimiter(max_requests=rpm)
        else:
            from app.db import session as db_session

            active_url: object = (
                db_session._engine.url
                if db_session._engine is not None
                else settings.database_url
            )
            if _is_in_memory_sqlite_url(active_url):
                _shared_limiter = KeyedSlidingWindowRateLimiter(max_requests=rpm)
            else:
                _shared_limiter = DatabaseSlidingWindowRateLimiter(max_requests=rpm)
    return _shared_limiter

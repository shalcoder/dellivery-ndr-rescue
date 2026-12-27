from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.db.models import Base, RateLimitBucket, RateLimitEntry
from app.db.session import configure_database, get_session_factory, init_db
from app.tms.rate_limiter import (
    DatabaseSlidingWindowRateLimiter,
    KeyedSlidingWindowRateLimiter,
    get_shared_rate_limiter,
    reset_shared_rate_limiter,
)


@pytest.mark.asyncio
async def test_shared_db_rate_limiter_enforces_limit_across_instances(tmp_path: Path) -> None:
    db_file = tmp_path / "rl_shared.db"
    db_url = f"sqlite:///{db_file}"

    engine_api = configure_database(db_url)
    init_db(engine_api)
    factory_api = get_session_factory()

    # Separate engine + sessionmaker simulating an independent Worker process
    engine_worker = create_engine(db_url, connect_args={"check_same_thread": False, "timeout": 15})
    factory_worker = sessionmaker(bind=engine_worker, autoflush=False, expire_on_commit=False)

    try:
        limiter_api = DatabaseSlidingWindowRateLimiter(
            max_requests=2, window_seconds=0.35, session_factory=factory_api
        )
        limiter_worker = DatabaseSlidingWindowRateLimiter(
            max_requests=2, window_seconds=0.35, session_factory=factory_worker
        )

        t0 = time.monotonic()
        w1 = await limiter_api.acquire("key_shared")
        w2 = await limiter_worker.acquire("key_shared")
        # Independent key must not be blocked by key_shared
        w_other = await limiter_worker.acquire("key_other")
        assert w1 == 0.0
        assert w2 == 0.0
        assert w_other == 0.0

        # Third request on key_shared from API must wait for window expiry
        w3 = await limiter_api.acquire("key_shared")
        elapsed = time.monotonic() - t0
        assert w3 > 0.0
        assert elapsed >= 0.25
    finally:
        engine_worker.dispose()


@pytest.mark.asyncio
async def test_db_rate_limiter_handles_sqlite_naive_datetimes(tmp_path: Path) -> None:
    db_file = tmp_path / "rl_naive.db"
    engine = configure_database(f"sqlite:///{db_file}")
    init_db(engine)
    factory = get_session_factory()

    # Insert a naive timestamp directly via SQL (mimicking SQLite string storage without tzinfo)
    naive_recent = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(milliseconds=100)
    with factory() as db:
        db.add(RateLimitBucket(key_id="k_naive"))
        db.commit()
        db.execute(
            text("INSERT INTO rate_limit_entries (key_id, acquired_at) VALUES (:k, :ts)"),
            {"k": "k_naive", "ts": naive_recent.isoformat(sep=" ")},
        )
        db.commit()

    limiter = DatabaseSlidingWindowRateLimiter(
        max_requests=1, window_seconds=0.3, session_factory=factory
    )
    # Must NOT raise TypeError comparing offset-naive vs offset-aware datetimes
    wait = await limiter.acquire("k_naive")
    assert wait >= 0.05

    with factory() as db:
        entries = db.execute(
            select(RateLimitEntry).where(RateLimitEntry.key_id == "k_naive")
        ).scalars().all()
        assert len(entries) >= 1


@pytest.mark.asyncio
async def test_configure_database_resets_shared_rate_limiter_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db1 = tmp_path / "swap1.db"
    db2 = tmp_path / "swap2.db"

    monkeypatch.setenv("RATE_LIMITER_BACKEND", "auto")
    monkeypatch.setenv("TMS_RATE_LIMIT_RPM", "5")
    get_settings.cache_clear()
    reset_shared_rate_limiter()

    e1 = configure_database(f"sqlite:///{db1}")
    init_db(e1)
    lim1 = get_shared_rate_limiter()
    assert isinstance(lim1, DatabaseSlidingWindowRateLimiter)
    await lim1.acquire("k_swap")

    # Swapping DB disposes e1 and must reset shared limiter so lim2 does NOT touch disposed e1
    e2 = configure_database(f"sqlite:///{db2}")
    init_db(e2)
    lim2 = get_shared_rate_limiter()
    assert lim2 is not lim1
    assert isinstance(lim2, DatabaseSlidingWindowRateLimiter)
    assert await lim2.acquire("k_swap") == 0.0

    with get_session_factory()() as db:
        count = db.execute(select(RateLimitEntry)).scalars().all()
        assert len(count) == 1

    # In-memory sqlite with backend=auto selects KeyedSlidingWindowRateLimiter
    configure_database("sqlite:///:memory:")
    lim_mem = get_shared_rate_limiter()
    assert isinstance(lim_mem, KeyedSlidingWindowRateLimiter)

    # SQLAlchemy 2.1 / bare sqlite:// in-memory form also selects KeyedSlidingWindowRateLimiter
    configure_database("sqlite://")
    lim_mem_bare = get_shared_rate_limiter()
    assert isinstance(lim_mem_bare, KeyedSlidingWindowRateLimiter)

    # Missing table fallback works cleanly without crashing
    e3 = configure_database(f"sqlite:///{tmp_path / 'no_tables.db'}")
    assert Base.metadata is not None
    _ = e3
    lim_missing = DatabaseSlidingWindowRateLimiter(max_requests=2, window_seconds=0.2)
    assert await lim_missing.acquire("k_fallback") == 0.0

    reset_shared_rate_limiter()
    get_settings.cache_clear()

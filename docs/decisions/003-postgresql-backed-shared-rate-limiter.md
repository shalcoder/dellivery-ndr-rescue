# ADR 003: PostgreSQL-Backed Shared Sliding-Window Rate Limiter

- **Status**: Accepted
- **Date**: 2026-12-26

## Context

The Dellivery TMS enforces a strict **30 requests/minute (RPM)** limit per API key. In our finalized deployment topology (**Render Starter API + Render Starter Worker + Supabase Pro PostgreSQL**), **both** the API web service (handling interactive chat, eval requests, pincode checks, and manual sync) and the persistent background worker (draining `outbox_jobs` and polling `/v1/ndr`) call the TMS concurrently using the same `TMS_API_KEY`. An in-memory per-process rate limiter cannot coordinate across two separate Render services and would allow up to `2 × 28 = 56 RPM`, triggering `429` throttling.

## Decision

We implement a **PostgreSQL-backed sliding-window rate limiter** (`DatabaseSlidingWindowRateLimiter` in `backend/app/tms/rate_limiter.py`) behind `RateLimiterProtocol`, backed by two Alembic-managed tables (`rate_limit_buckets` and `rate_limit_entries`):

1. **Key Hashing**: Buckets are keyed by `hash_api_key(api_key)` (16-char SHA-256 prefix), never plaintext API keys.
2. **Cross-Process Serialization**:
   - On PostgreSQL (Supabase Pro), `acquire(key_id)` runs inside `asyncio.to_thread(...)`, upserts `rate_limit_buckets`, locks the key's bucket row via `SELECT ... FOR UPDATE`, deletes entries older than `window_seconds` (`60s`), counts remaining entries, and either inserts a new `RateLimitEntry` or commits (releasing the row lock) and sleeps until the earliest entry expires before retrying.
   - On file-backed SQLite, `BEGIN IMMEDIATE` (with lock retry) coordinates safely across threads/connections.
3. **Graceful Local/Test Compatibility (`RATE_LIMITER_BACKEND=auto`)**:
   - `"auto"` uses `DatabaseSlidingWindowRateLimiter` when backed by PostgreSQL or initialized persistent DB tables, and falls back transparently to `KeyedSlidingWindowRateLimiter` (in-memory) when running isolated unit tests without initialized DB tables or with `:memory:` SQLite.
   - `DatabaseSlidingWindowRateLimiter` resolves `get_session_factory()` dynamically and `configure_database()` resets the cached shared limiter so test harnesses switching databases never hit a disposed SQLAlchemy engine.

## Consequences

- **Positive**: Enforces the `28 RPM` per-key ceiling accurately across Render API and Worker processes with **zero additional infrastructure** (no Redis instance cost or operational surface), while preserving fast in-memory behavior for isolated unit tests.
- **Negative**: Adds one tiny indexed DB transaction per outbound TMS call (~1–3 ms on Supabase Pro), which is negligible relative to TMS HTTP latency (50–500 ms) and the 28 RPM throughput cap.

## Alternatives Rejected

1. **Managed Redis (`Upstash` / Render Key-Value)**: Rejected because the finalized stack deploys to Render Starter API + Render Starter Worker + Supabase Pro PostgreSQL with no Redis instance provisioned; introducing Redis solely for 28 RPM coordination adds cost, secret management, and another failure mode.
2. **Process-Local In-Memory Limiter Only**: Rejected because Render API and Render Worker run in separate containers and would exceed the 30 RPM TMS key limit under concurrent load.
3. **Static Token Split (e.g., 14 RPM API / 14 RPM Worker)**: Rejected because it halves burst capacity for interactive/eval requests when the worker is idle and vice versa during batch NDR polling.

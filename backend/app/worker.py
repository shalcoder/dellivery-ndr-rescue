from __future__ import annotations

import asyncio
import os
import signal
import socket
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.security import encrypt_secret, hash_api_key
from app.db.models import SyncCursor
from app.db.session import get_session_factory
from app.tms.client import HttpxTmsClient, TmsClientProtocol
from app.tms.operations import TmsOperationExecutor, poll_open_ndrs
from app.tms.outbox import claim_next_outbox_job, process_outbox_job, reclaim_stale_jobs

logger = get_logger("app.worker")


async def wait_for_db_ready(
    session_factory_getter: Any = get_session_factory,
    *,
    max_wait_seconds: float = 60.0,
    poll_interval: float = 2.0,
    stop_event: asyncio.Event | None = None,
) -> bool:
    """Wait until the database is reachable and outbox tables exist."""
    deadline = time.monotonic() + max_wait_seconds
    while True:
        if stop_event is not None and stop_event.is_set():
            return False
        try:
            factory = session_factory_getter()
            with factory() as db:
                db.execute(text("SELECT 1"))
                inspector = inspect(db.get_bind())
                if inspector.has_table("outbox_jobs") and inspector.has_table("sync_cursors"):
                    return True
        except Exception as exc:
            logger.warning("worker_waiting_for_db", error=type(exc).__name__)

        if time.monotonic() >= deadline:
            logger.error("worker_db_readiness_timeout", max_wait_seconds=max_wait_seconds)
            return False

        if stop_event is not None:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
                return False
            except asyncio.TimeoutError:
                pass
        else:
            await asyncio.sleep(poll_interval)


def _upsert_cursor(db: Session, key: str, value: str, now: datetime) -> None:
    cursor = db.execute(select(SyncCursor).where(SyncCursor.key == key)).scalar_one_or_none()
    if cursor is None:
        db.add(SyncCursor(key=key, value=value, updated_at=now))
    else:
        cursor.value = value
        cursor.updated_at = now


def _update_worker_heartbeat(
    db: Session,
    *,
    status: str = "running",
    record_success: bool = False,
) -> None:
    now = datetime.now(timezone.utc)
    iso = now.isoformat()
    _upsert_cursor(db, "worker_heartbeat", iso, now)
    _upsert_cursor(db, "worker_status", status, now)
    if record_success:
        _upsert_cursor(db, "worker_last_success", iso, now)
    db.commit()


async def run_worker_tick(
    session_factory: sessionmaker[Session],
    worker_id: str,
    *,
    executor: TmsOperationExecutor | None = None,
    tms_client: TmsClientProtocol | None = None,
    last_ndr_poll_monotonic: float | None = None,
    lock_timeout_seconds: int | None = None,
    ndr_poll_interval_seconds: float | None = None,
    max_jobs_per_tick: int = 10,
) -> dict[str, Any]:
    """Execute one full worker tick: reclaim stale locks, drain outbox, poll NDRs, heartbeat."""
    settings = get_settings()
    exec_ = executor or TmsOperationExecutor()
    timeout_sec = (
        settings.worker_lock_timeout_seconds
        if lock_timeout_seconds is None
        else lock_timeout_seconds
    )
    poll_interval = (
        settings.worker_ndr_poll_interval_seconds
        if ndr_poll_interval_seconds is None
        else ndr_poll_interval_seconds
    )

    with session_factory() as db:
        reclaimed = reclaim_stale_jobs(db, lock_timeout_seconds=timeout_sec)

    processed = 0
    succeeded = 0
    for _ in range(max_jobs_per_tick):
        with session_factory() as db:
            job = claim_next_outbox_job(db, worker_id)
            if job is None:
                break
            processed += 1
            ok = await process_outbox_job(db, job, executor=exec_, tms_client=tms_client)
            if ok:
                succeeded += 1

    ndr_polled = False
    new_last_ndr_poll = last_ndr_poll_monotonic
    now_mono = time.monotonic()
    if poll_interval > 0 and (
        last_ndr_poll_monotonic is None or (now_mono - last_ndr_poll_monotonic) >= poll_interval
    ):
        key = settings.tms_api_key.strip()
        if tms_client is not None or key:
            client = tms_client or HttpxTmsClient(api_key=key)
            try:
                with session_factory() as db:
                    await poll_open_ndrs(
                        db,
                        client,
                        tms_key_hash=hash_api_key(key) if key else None,
                        tms_key_enc=encrypt_secret(key, settings.secret_key) if key else None,
                    )
                ndr_polled = True
            except Exception as exc:
                logger.warning("worker_ndr_poll_failed", error=type(exc).__name__)
        new_last_ndr_poll = now_mono

    with session_factory() as db:
        _update_worker_heartbeat(db, status="running", record_success=(succeeded > 0 or ndr_polled))

    return {
        "reclaimed": reclaimed,
        "processed": processed,
        "succeeded": succeeded,
        "ndr_polled": ndr_polled,
        "last_ndr_poll_monotonic": new_last_ndr_poll,
    }


def _install_signal_handlers(stop_event: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()

    def _trigger_stop(*_: Any) -> None:
        if not loop.is_closed():
            loop.call_soon_threadsafe(stop_event.set)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            signal.signal(sig, _trigger_stop)


async def run_worker(
    stop_event: asyncio.Event | None = None,
    *,
    install_signals: bool = True,
) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    stop = stop_event or asyncio.Event()
    if install_signals:
        _install_signal_handlers(stop)

    worker_id = f"worker-{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
    logger.info(
        "worker_starting",
        worker_id=worker_id,
        env=settings.app_env,
        poll_interval_seconds=settings.worker_poll_interval_seconds,
        ndr_poll_interval_seconds=settings.worker_ndr_poll_interval_seconds,
    )

    ready = await wait_for_db_ready(get_session_factory, stop_event=stop)
    if not ready:
        logger.warning("worker_stopped_before_ready", worker_id=worker_id)
        return

    executor = TmsOperationExecutor()
    last_ndr_poll: float | None = None
    session_factory = get_session_factory()

    while not stop.is_set():
        try:
            tick_result = await run_worker_tick(
                session_factory,
                worker_id,
                executor=executor,
                last_ndr_poll_monotonic=last_ndr_poll,
            )
            last_ndr_poll = tick_result["last_ndr_poll_monotonic"]
        except Exception as exc:
            logger.error("worker_tick_failed", worker_id=worker_id, error=type(exc).__name__)

        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.worker_poll_interval_seconds)
        except asyncio.TimeoutError:
            pass

    try:
        with session_factory() as db:
            _update_worker_heartbeat(db, status="stopped")
    except Exception:
        pass
    logger.info("worker_stopped", worker_id=worker_id)


def main() -> None:
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()

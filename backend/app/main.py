from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.eval_routes import router as eval_router
from app.api.ops_routes import router as ops_router
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.session import get_engine, init_db

logger = get_logger("app.main")


def validate_production_config(settings: Any) -> None:
    """Fail fast in production when operations auth credentials are missing or weak."""
    if not getattr(settings, "is_production", False):
        return
    ops_token = (getattr(settings, "ops_api_token", "") or "").strip()
    if not ops_token or len(ops_token) < 16:
        raise RuntimeError(
            "OPS_API_TOKEN must be set to a non-whitespace secret of at least 16 characters in production"
        )
    secret_key = (getattr(settings, "secret_key", "") or "").strip()
    if not secret_key or secret_key == "dev-only-change-in-production-dellivery-ndr-key":
        logger.warning("insecure_default_secret_key_in_production")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    validate_production_config(settings)
    if get_engine().dialect.name != "postgresql":
        init_db()

    stop_event = asyncio.Event()
    worker_task: asyncio.Task[None] | None = None
    if settings.enable_embedded_worker:
        from app.worker import run_worker

        worker_task = asyncio.create_task(run_worker(stop_event=stop_event, install_signals=False))
        logger.info("embedded_worker_enabled")

    logger.info(
        "service_started",
        env=settings.app_env,
        eval_endpoints_enabled=settings.enable_eval_endpoints,
        llm_provider=settings.llm_provider,
        embedded_worker=settings.enable_embedded_worker,
    )
    try:
        yield
    finally:
        if worker_task is not None:
            stop_event.set()
            try:
                await asyncio.wait_for(worker_task, timeout=10.0)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                worker_task.cancel()
                try:
                    await worker_task
                except asyncio.CancelledError:
                    pass


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Dellivery NDR Rescue",
        version="1.0.0",
        description="Multilingual AI-assisted delivery recovery platform for Dellivery",
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None if settings.is_production else "/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Correlation-Id", "Idempotency-Key"],
    )

    app.include_router(eval_router)
    app.include_router(ops_router)
    return app


app = create_app()

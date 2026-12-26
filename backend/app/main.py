from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.eval_routes import router as eval_router
from app.api.ops_routes import router as ops_router
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.session import get_engine, init_db

logger = get_logger("app.main")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    if get_engine().dialect.name != "postgresql":
        init_db()
    logger.info(
        "service_started",
        env=settings.app_env,
        eval_endpoints_enabled=settings.enable_eval_endpoints,
        llm_provider=settings.llm_provider,
    )
    yield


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
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(eval_router)
    app.include_router(ops_router)
    return app


app = create_app()

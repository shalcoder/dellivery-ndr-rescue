from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "staging", "production", "test"] = "development"
    log_level: str = "INFO"
    secret_key: str = Field(default="dev-only-change-in-production-dellivery-ndr-key")
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    timezone: str = "Asia/Kolkata"

    database_url: str = "sqlite:///./dellivery_ndr.db"

    enable_eval_endpoints: bool = True
    ops_api_token: str = ""
    judge_ops_token: str = ""
    judge_ops_token_expires_at: str = ""

    tms_base_url: str = "https://d2fx6o52qv8n2b.cloudfront.net"
    tms_api_key: str = ""
    tms_rate_limit_rpm: int = Field(default=28, ge=1, le=30)
    tms_timeout_seconds: float = Field(default=12.0, gt=0.5, le=60.0)
    tms_max_retries: int = Field(default=5, ge=0, le=10)

    llm_provider: Literal["none", "gemini"] = "none"
    llm_api_key: str = ""
    gemini_api_key: str = ""
    llm_model: str = "gemini-2.5-flash"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    llm_timeout_seconds: float = Field(default=8.0, gt=0.5, le=30.0)

    rate_limiter_backend: Literal["auto", "database", "memory"] = "auto"

    worker_poll_interval_seconds: float = Field(default=2.0, gt=0.1, le=60.0)
    worker_ndr_poll_interval_seconds: float = Field(default=60.0, ge=0.0, le=3600.0)
    worker_lock_timeout_seconds: int = Field(default=120, ge=10, le=3600)
    worker_max_attempts: int = Field(default=5, ge=1, le=20)
    worker_heartbeat_stale_seconds: int = Field(default=180, ge=30, le=3600)
    enable_embedded_worker: bool = False

    cost_per_contact_inr: float = Field(default=1.80, ge=0.0)
    avg_rto_cost_inr: float = Field(default=175.0, ge=0.0)
    reattempt_delivery_success_rate: float = Field(default=0.72, ge=0.0, le=1.0)

    @property
    def effective_llm_api_key(self) -> str:
        return (self.llm_api_key or self.gemini_api_key).strip()

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return origins or ["*"]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()

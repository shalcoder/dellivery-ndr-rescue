from __future__ import annotations

import logging
import sys
from typing import Any

import structlog

from app.core.privacy import scrub_for_logs

SENSITIVE_KEYS = frozenset(
    {
        "phone",
        "customer_phone",
        "customer_name",
        "address",
        "line1",
        "address_line1",
        "landmark",
        "address_landmark",
        "payment_link",
        "payment_url",
        "message",
        "text",
        "raw_message",
        "customer_message",
        "tms_api_key",
        "tms_key_enc",
        "api_key",
        "ops_api_token",
        "gemini_api_key",
        "llm_api_key",
        "database_url",
        "secret_key",
        "authorization",
        "cookie",
        "x-api-key",
        "x-goog-api-key",
        "token",
        "secret",
        "password",
    }
)


def _scrub_value(value: Any) -> Any:
    if isinstance(value, str):
        return scrub_for_logs(value)
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if str(k).lower() in SENSITIVE_KEYS:
                out[k] = "[REDACTED]"
            else:
                out[k] = _scrub_value(v)
        return out
    if isinstance(value, list):
        return [_scrub_value(item) for item in value]
    return value


def _pii_scrubber(_: Any, __: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    for key in list(event_dict.keys()):
        if key.lower() in SENSITIVE_KEYS:
            event_dict[key] = "[REDACTED]"
        else:
            event_dict[key] = _scrub_value(event_dict[key])
    return event_dict


def configure_logging(level: str = "INFO") -> None:
    log_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
        force=True,
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _pii_scrubber,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name or "dellivery_ndr")

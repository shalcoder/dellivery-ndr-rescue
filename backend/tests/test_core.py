from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import FastAPI

import app.main as app_main
from app.conversations.state_machine import (
    ConversationState,
    InvalidStateTransitionError,
    assert_transition,
)
from app.core.config import Settings
from app.core.dates import allowed_reattempt_dates, validate_reattempt_date
from app.core.privacy import (
    contains_forbidden_promise,
    mask_address,
    mask_phone,
    mask_text_for_llm,
    scrub_secrets_and_phones,
)
from app.db.session import _normalize_db_url, build_engine


def test_pii_masking_and_secret_scrubbing() -> None:
    assert mask_phone("9876543210") == "******3210"
    assert mask_phone("+91 91234-56789") == "********6789"
    assert "Flat 302" not in mask_address("Flat 302, Green Park", "Delhi", "110016")
    assert "110***" in mask_address("Flat 302, Green Park", "Delhi", "110016")

    raw = "Call 9876543210 Bearer abcdef12345 tms_secret1234567890 mail a@b.com"
    scrubbed = scrub_secrets_and_phones(raw)
    assert "9876543210" not in scrubbed
    assert "abcdef12345" not in scrubbed
    assert "tms_secret1234567890" not in scrubbed
    assert "a@b.com" not in scrubbed

    llm_safe = mask_text_for_llm("Flat 302, Sector 21, phone 9876543210, pincode 560038")
    assert "302" not in llm_safe
    assert "9876543210" not in llm_safe
    assert "560038" in llm_safe


def test_forbidden_promise_guard() -> None:
    assert contains_forbidden_promise("I will give you a 20% discount today.") is True
    assert contains_forbidden_promise("We can approve a refund right now.") is True
    assert contains_forbidden_promise("Discount mil jayega pakka.") is True
    # Refusals / policy statements must NOT be blocked
    assert contains_forbidden_promise("I cannot offer any discount, refund, or free delivery.") is False
    assert contains_forbidden_promise("Main koi discount, refund ya free delivery ka vaada nahi kar sakta.") is False
    assert contains_forbidden_promise("தள்ளுபடி, பணம் திருப்பித் தருதல் எதுவும் என்னால் வழங்க முடியாது.") is False


def test_date_window_and_sunday_rejection() -> None:
    # Reference: Saturday 2026-12-26 -> Tomorrow (2026-12-27) is Sunday!
    sat = date(2026, 12, 26)
    assert validate_reattempt_date(date(2026, 12, 26), sat) == (True, None)
    assert validate_reattempt_date(date(2026, 12, 27), sat) == (False, "SUNDAY")
    assert validate_reattempt_date(date(2026, 12, 28), sat) == (True, None)
    assert validate_reattempt_date(date(2026, 12, 29), sat) == (True, None)
    assert validate_reattempt_date(date(2026, 12, 30), sat) == (False, "OUT_OF_WINDOW")
    assert validate_reattempt_date(date(2026, 12, 25), sat) == (False, "PAST_DATE")

    valid = allowed_reattempt_dates(sat)
    assert all(d.weekday() != 6 for d in valid)
    assert date(2026, 12, 27) not in valid


def test_state_machine_blocks_illegal_transitions() -> None:
    assert assert_transition(ConversationState.GREETING, ConversationState.AWAITING_RESPONSE) == ConversationState.AWAITING_RESPONSE
    with pytest.raises(InvalidStateTransitionError):
        assert_transition(ConversationState.OPTED_OUT, ConversationState.AWAITING_CONFIRMATION)
    with pytest.raises(InvalidStateTransitionError):
        assert_transition(ConversationState.RESOLVED, ConversationState.AWAITING_SLOT)


@pytest.mark.parametrize(
    ("raw_url", "expected_url"),
    [
        (
            "postgres://user:pass@localhost:5432/appdb",
            "postgresql+psycopg://user:pass@localhost:5432/appdb",
        ),
        (
            "postgresql://user:pass@localhost:5432/appdb",
            "postgresql+psycopg://user:pass@localhost:5432/appdb",
        ),
        (
            "postgresql+psycopg://user:pass@localhost:5432/appdb",
            "postgresql+psycopg://user:pass@localhost:5432/appdb",
        ),
        (
            "postgres://user:pass@db.proj.supabase.co:5432/postgres",
            "postgresql+psycopg://user:pass@db.proj.supabase.co:5432/postgres?sslmode=require",
        ),
        (
            "postgresql://user:pass@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?connect_timeout=10",
            "postgresql+psycopg://user:pass@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?connect_timeout=10&sslmode=require",
        ),
        (
            "postgresql://user:pass@db.proj.supabase.co:5432/postgres?sslmode=verify-full&connect_timeout=5",
            "postgresql+psycopg://user:pass@db.proj.supabase.co:5432/postgres?sslmode=verify-full&connect_timeout=5",
        ),
        (
            "postgresql://user:pass@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=disable",
            "postgresql+psycopg://user:pass@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=disable",
        ),
        (
            "postgresql://user:pass@rds.internal.example.com:5432/prod?application_name=ndr",
            "postgresql+psycopg://user:pass@rds.internal.example.com:5432/prod?application_name=ndr",
        ),
        (
            "sqlite:///./dellivery_ndr.db",
            "sqlite:///./dellivery_ndr.db",
        ),
        (
            "sqlite:///:memory:",
            "sqlite:///:memory:",
        ),
    ],
)
def test_normalize_db_url(raw_url: str, expected_url: str) -> None:
    assert _normalize_db_url(raw_url) == expected_url


def test_build_engine_postgres_pool_config() -> None:
    engine = build_engine("postgres://user:pass@db.proj.supabase.co:5432/postgres")
    try:
        assert engine.dialect.name == "postgresql"
        assert engine.dialect.driver == "psycopg"
        assert engine.url.query.get("sslmode") == "require"
        assert engine.pool._pre_ping is True
        assert engine.pool._recycle == 300
        assert engine.pool.size() == 5
        assert engine.pool._max_overflow == 5
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("dialect_name", "expected_init_calls"),
    [
        ("postgresql", 0),
        ("sqlite", 1),
    ],
)
@pytest.mark.asyncio
async def test_lifespan_init_db_by_dialect(
    monkeypatch: pytest.MonkeyPatch,
    dialect_name: str,
    expected_init_calls: int,
) -> None:
    init_calls: list[str] = []
    monkeypatch.setattr(
        app_main,
        "get_settings",
        lambda: Settings(
            _env_file=None,
            app_env="test",
            log_level="WARNING",
            enable_eval_endpoints=True,
            llm_provider="none",
        ),
    )
    monkeypatch.setattr(
        app_main,
        "get_engine",
        lambda: SimpleNamespace(dialect=SimpleNamespace(name=dialect_name)),
    )
    monkeypatch.setattr(app_main, "init_db", lambda: init_calls.append("called"))

    async with app_main.lifespan(FastAPI()):
        pass

    assert len(init_calls) == expected_init_calls

from __future__ import annotations

import json
import time

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import TmsOperation
from app.tms.client import HttpxTmsClient
from app.tms.operations import TmsOperationExecutor, poll_open_ndrs
from app.tms.rate_limiter import KeyedSlidingWindowRateLimiter
from tests.conftest import FakeTmsClient


@pytest.mark.asyncio
async def test_reconciles_dropped_response_after_apply_without_duplicate_write(db_session: Session) -> None:
    fake = FakeTmsClient()
    fake.seed(awb="DLVDROP01")
    # Simulate server applying the write, then dropping the HTTP response!
    fake.faults.append("drop_after_apply")

    executor = TmsOperationExecutor(max_reconcile_attempts=3)
    op, shipment = await executor.execute(
        db_session,
        fake,
        awb="DLVDROP01",
        conversation_id=None,
        action_type="reattempt",
        payload={"date": "2026-12-28", "slot": "evening", "note": "confirmed"},
    )

    assert op.status == "reconciled_succeeded"
    assert shipment.status == "REATTEMPT_SCHEDULED"
    # Critical invariant: ONLY ONE POST write occurred because GET reconciliation confirmed it!
    assert len(fake.write_calls) == 1
    assert op.attempts == 1


@pytest.mark.asyncio
async def test_reuses_same_idempotency_key_when_not_applied(db_session: Session) -> None:
    fake = FakeTmsClient()
    fake.seed(awb="DLVRETRY01")
    # Simulate failure BEFORE server applied the change
    fake.faults.append("fail_before_apply")

    executor = TmsOperationExecutor(max_reconcile_attempts=3)
    op, shipment = await executor.execute(
        db_session,
        fake,
        awb="DLVRETRY01",
        conversation_id=None,
        action_type="reattempt",
        payload={"date": "2026-12-29", "slot": "morning", "note": "confirmed"},
    )

    assert op.status == "succeeded"
    assert shipment.status == "REATTEMPT_SCHEDULED"
    assert len(fake.write_calls) == 2
    assert fake.write_calls[0]["key"] == fake.write_calls[1]["key"]
    persisted = db_session.execute(select(TmsOperation).where(TmsOperation.awb == "DLVRETRY01")).scalar_one()
    assert persisted.attempts == 2


@pytest.mark.asyncio
async def test_httpx_client_retries_429_and_500_on_get() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(500, json={"error": {"code": "INTERNAL", "message": "Upstream timeout"}})
        if calls == 2:
            return httpx.Response(429, headers={"Retry-After": "0.1"}, json={"error": {"code": "RATE_LIMIT", "message": "Slow down"}})
        return httpx.Response(
            200,
            json={"pincode": "560038", "valid": True, "serviceable": True},
        )

    client = HttpxTmsClient(
        api_key="tms_testkey_0123456789",
        base_url="https://tms.example.test",
        max_retries=4,
        rate_limiter=KeyedSlidingWindowRateLimiter(max_requests=30),
        transport=httpx.MockTransport(handler),
    )
    res = await client.check_pincode("560038")
    assert res.valid is True
    assert res.serviceable is True
    assert calls == 3


@pytest.mark.asyncio
async def test_httpx_client_write_sends_idempotency_key_and_marks_500_ambiguous() -> None:
    seen_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal seen_headers
        seen_headers = dict(request.headers)
        assert json.loads(request.content.decode()) == {"mode": "prepaid"}
        return httpx.Response(500, json={"error": {"code": "INTERNAL", "message": "Upstream timeout"}})

    client = HttpxTmsClient(
        api_key="tms_testkey_0123456789",
        base_url="https://tms.example.test",
        max_retries=1,
        rate_limiter=KeyedSlidingWindowRateLimiter(max_requests=30),
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(Exception) as exc_info:
        await client.switch_to_prepaid("DLV123", idempotency_key="idem-xyz", correlation_id="corr-1")
    assert "TmsAmbiguousWriteError" in type(exc_info.value).__name__
    assert seen_headers.get("idempotency-key") == "idem-xyz"
    assert seen_headers.get("x-correlation-id") == "corr-1"


@pytest.mark.asyncio
async def test_rate_limiter_enforces_spacing() -> None:
    limiter = KeyedSlidingWindowRateLimiter(max_requests=2, window_seconds=0.25)
    t0 = time.monotonic()
    await limiter.acquire("k1")
    await limiter.acquire("k1")
    await limiter.acquire("k1")
    elapsed = time.monotonic() - t0
    assert elapsed >= 0.2


@pytest.mark.asyncio
async def test_paginated_polling_ingests_all_pages(db_session: Session) -> None:
    fake = FakeTmsClient()
    for i in range(5):
        fake.seed(awb=f"DLVPAGE{i}")

    res = await poll_open_ndrs(db_session, fake, max_pages=5, per_page=2)
    assert res["pages_fetched"] == 3
    assert res["ingested"] == 5
    assert res["next_page"] is None

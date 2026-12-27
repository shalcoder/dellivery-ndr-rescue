from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.conversations.orchestrator import ConversationOrchestrator
from app.conversations.state_machine import ConversationState
from app.db.models import Conversation, OutboxJob, Shipment, SyncCursor, TimelineEvent, TmsOperation
from app.db.session import get_session_factory
from app.tms.operations import TmsOperationExecutor, upsert_shipment_from_tms
from app.tms.outbox import (
    claim_next_outbox_job,
    enqueue_tms_write_job,
    flush_outbox_job,
    reclaim_stale_jobs,
)
from app.tms.schemas import TmsAmbiguousWriteError, TmsApiError
from app.worker import run_worker_tick
from tests.conftest import FakeTmsClient


def _seed_shipment_and_conv(
    db: Session,
    fake: FakeTmsClient,
    *,
    awb: str,
    conv_id: str,
    state: str = ConversationState.EXECUTING_TMS.value,
    opted_out: bool = False,
    human_takeover: bool = False,
) -> tuple[Shipment, Conversation]:
    fake.seed(awb=awb)
    ship = upsert_shipment_from_tms(
        db,
        ndr=fake.ndrs[awb],
        tms_shipment=fake.shipments[awb],
    )
    ship.opted_out = opted_out
    ship.human_takeover = human_takeover
    conv = Conversation(
        id=conv_id,
        awb=awb,
        channel="whatsapp_web",
        language="en",
        state=state,
        reason_code="CUSTOMER_NOT_REACHABLE",
        opted_out=opted_out,
        human_takeover=human_takeover,
    )
    db.add(conv)
    db.commit()
    return ship, conv


def test_inline_claim_prevents_worker_steal_and_stores_no_plaintext_key(db_session: Session) -> None:
    fake = FakeTmsClient()
    _seed_shipment_and_conv(db_session, fake, awb="DLVOUTBOX01", conv_id="conv_outbox_01")

    op, job = enqueue_tms_write_job(
        db_session,
        awb="DLVOUTBOX01",
        conversation_id="conv_outbox_01",
        action_type="reattempt",
        payload={"date": "2026-12-28", "slot": "morning", "note": "inline"},
        outcome_label="reattempt_scheduled",
        correlation_id="corr-inline-1",
        claim_for_inline=True,
    )
    db_session.commit()

    assert op.status == "pending"
    assert job.status == "processing"
    assert job.locked_by == "inline:corr-inline-1"
    assert job.locked_at is not None
    # Credential hygiene: never persist plaintext API keys in payload_json
    assert "tms_api_key" not in job.payload_json
    assert "api_key" not in str(job.payload_json).lower()

    # Worker must NOT steal an active inline-claimed job
    stolen = claim_next_outbox_job(db_session, "worker-1")
    assert stolen is None


@pytest.mark.asyncio
async def test_flush_outbox_job_handles_success_4xx_and_ambiguous_backoff(db_session: Session) -> None:
    fake = FakeTmsClient()
    _seed_shipment_and_conv(db_session, fake, awb="DLVFLUSH_OK", conv_id="conv_flush_ok")
    _, job_ok = enqueue_tms_write_job(
        db_session,
        awb="DLVFLUSH_OK",
        conversation_id="conv_flush_ok",
        action_type="reattempt",
        payload={"date": "2026-12-28", "slot": "evening", "note": "ok"},
        outcome_label="reattempt_scheduled",
        correlation_id="corr-ok",
        claim_for_inline=True,
    )
    db_session.commit()

    op, ship = await flush_outbox_job(
        db_session, job_ok, fake, executor=TmsOperationExecutor(max_reconcile_attempts=2)
    )
    assert op.status == "succeeded"
    assert ship.status == "REATTEMPT_SCHEDULED"
    db_session.refresh(job_ok)
    assert job_ok.status == "completed"
    assert job_ok.completed_at is not None
    assert job_ok.locked_at is None
    assert job_ok.locked_by is None

    # Definitive 4xx (Sunday rejected by TMS) -> OutboxJob failed
    _seed_shipment_and_conv(db_session, fake, awb="DLVFLUSH_4XX", conv_id="conv_flush_4xx")
    _, job_4xx = enqueue_tms_write_job(
        db_session,
        awb="DLVFLUSH_4XX",
        conversation_id="conv_flush_4xx",
        action_type="reattempt",
        payload={"date": "2026-12-27", "slot": "morning", "note": "sunday"},
        outcome_label="reattempt_scheduled",
        correlation_id="corr-4xx",
        claim_for_inline=True,
    )
    db_session.commit()

    with pytest.raises(TmsApiError) as exc_4xx:
        await flush_outbox_job(
            db_session, job_4xx, fake, executor=TmsOperationExecutor(max_reconcile_attempts=2)
        )
    assert exc_4xx.value.error_code == "SUNDAY"
    db_session.refresh(job_4xx)
    assert job_4xx.status == "failed"
    assert job_4xx.last_error == "SUNDAY"
    assert job_4xx.locked_at is None

    # TmsAmbiguousWriteError -> back to pending with incremented attempts + backoff
    _seed_shipment_and_conv(db_session, fake, awb="DLVFLUSH_AMB", conv_id="conv_flush_amb")
    fake.faults = ["fail_before_apply", "fail_before_apply"]
    _, job_amb = enqueue_tms_write_job(
        db_session,
        awb="DLVFLUSH_AMB",
        conversation_id="conv_flush_amb",
        action_type="reattempt",
        payload={"date": "2026-12-29", "slot": "afternoon", "note": "amb"},
        outcome_label="reattempt_scheduled",
        correlation_id="corr-amb",
        claim_for_inline=True,
        max_attempts=3,
    )
    db_session.commit()

    before = datetime.now(timezone.utc)
    with pytest.raises(TmsAmbiguousWriteError):
        await flush_outbox_job(
            db_session, job_amb, fake, executor=TmsOperationExecutor(max_reconcile_attempts=2)
        )
    db_session.refresh(job_amb)
    assert job_amb.status == "pending"
    assert job_amb.attempts == 1
    assert job_amb.locked_at is None
    assert job_amb.locked_by is None
    avail = (
        job_amb.available_at.replace(tzinfo=timezone.utc)
        if job_amb.available_at.tzinfo is None
        else job_amb.available_at
    )
    assert avail > before + timedelta(seconds=5)


@pytest.mark.asyncio
async def test_worker_tick_resolves_escalated_preserves_stop_takeover_and_heartbeat(
    db_session: Session,
) -> None:
    fake = FakeTmsClient()
    factory = get_session_factory()

    # 1. ESCALATED_OPS job with prior ambiguous op (applied on TMS, inline response lost) ->
    #    worker reconciles idempotently via GET without a duplicate POST and transitions to RESOLVED
    _seed_shipment_and_conv(
        db_session,
        fake,
        awb="DLVWKR_ESC",
        conv_id="conv_wkr_esc",
        state=ConversationState.ESCALATED_OPS.value,
    )
    # Apply on fake TMS directly as if the first POST succeeded on TMS before timing out
    await fake.schedule_reattempt(
        "DLVWKR_ESC",
        date="2026-12-29",
        slot="morning",
        note="wkr",
        idempotency_key="seed-apply-1",
    )
    op_esc, _ = enqueue_tms_write_job(
        db_session,
        awb="DLVWKR_ESC",
        conversation_id="conv_wkr_esc",
        action_type="reattempt",
        payload={"date": "2026-12-29", "slot": "morning", "note": "wkr"},
        outcome_label="reattempt_scheduled",
        correlation_id="corr-wkr-esc",
    )
    op_esc.status = "ambiguous"
    op_esc.attempts = 1

    # 2. OPTED_OUT conversation must NOT be overwritten to RESOLVED
    _seed_shipment_and_conv(
        db_session,
        fake,
        awb="DLVWKR_STOP",
        conv_id="conv_wkr_stop",
        state=ConversationState.OPTED_OUT.value,
        opted_out=True,
    )
    enqueue_tms_write_job(
        db_session,
        awb="DLVWKR_STOP",
        conversation_id="conv_wkr_stop",
        action_type="opt_out",
        payload={},
        outcome_label="opt_out",
        correlation_id="corr-wkr-stop",
    )

    # 3. HUMAN_TAKEOVER conversation must NOT be overwritten to RESOLVED
    _seed_shipment_and_conv(
        db_session,
        fake,
        awb="DLVWKR_HO",
        conv_id="conv_wkr_ho",
        state=ConversationState.HUMAN_TAKEOVER.value,
        human_takeover=True,
    )
    enqueue_tms_write_job(
        db_session,
        awb="DLVWKR_HO",
        conversation_id="conv_wkr_ho",
        action_type="prepaid",
        payload={"mode": "prepaid"},
        outcome_label="prepaid_pending",
        correlation_id="corr-wkr-ho",
    )
    db_session.commit()

    writes_before_tick = len(fake.write_calls)
    tick = await run_worker_tick(
        factory,
        "worker-test-1",
        executor=TmsOperationExecutor(max_reconcile_attempts=2),
        tms_client=fake,
        ndr_poll_interval_seconds=0.0,
    )

    assert tick["processed"] == 3
    assert tick["succeeded"] == 3
    # DLVWKR_ESC reconciled via GET (0 extra writes), DLVWKR_STOP (1 write), DLVWKR_HO (1 write)
    assert len(fake.write_calls) == writes_before_tick + 2

    with factory() as verify_db:
        esc_conv = verify_db.execute(
            select(Conversation).where(Conversation.id == "conv_wkr_esc")
        ).scalar_one()
        assert esc_conv.state == ConversationState.RESOLVED.value
        assert esc_conv.outcome == "reattempt_scheduled"
        assert esc_conv.resolved_at is not None

        stop_conv = verify_db.execute(
            select(Conversation).where(Conversation.id == "conv_wkr_stop")
        ).scalar_one()
        assert stop_conv.state == ConversationState.OPTED_OUT.value

        ho_conv = verify_db.execute(
            select(Conversation).where(Conversation.id == "conv_wkr_ho")
        ).scalar_one()
        assert ho_conv.state == ConversationState.HUMAN_TAKEOVER.value
        assert ho_conv.outcome is None

        hb = verify_db.execute(
            select(SyncCursor).where(SyncCursor.key == "worker_heartbeat")
        ).scalar_one_or_none()
        assert hb is not None and len(hb.value) > 10

        worker_events = verify_db.execute(
            select(TimelineEvent).where(TimelineEvent.event_type == "WORKER_OUTBOX_COMPLETED")
        ).scalars().all()
        assert len(worker_events) == 3

        # Re-running tick when queue is empty processes 0 jobs (idempotent)
        tick2 = await run_worker_tick(
            factory,
            "worker-test-1",
            executor=TmsOperationExecutor(max_reconcile_attempts=2),
            tms_client=fake,
            ndr_poll_interval_seconds=0.0,
        )
        assert tick2["processed"] == 0


def test_reclaim_stale_jobs_requeues_and_dead_letters(db_session: Session) -> None:
    now = datetime.now(timezone.utc)
    stale_time = now - timedelta(seconds=300)

    # Active fresh lock -> must NOT be reclaimed
    db_session.add(
        OutboxJob(
            job_type="tms_write",
            dedupe_key="tms_write:fresh-lock",
            awb="DLVFRESH",
            payload_json={"action_type": "reattempt", "payload": {}},
            status="processing",
            attempts=0,
            max_attempts=5,
            locked_at=now,
            locked_by="inline:active",
            correlation_id="c1",
        )
    )
    # Expired lock below max_attempts -> requeued to pending
    db_session.add(
        OutboxJob(
            job_type="tms_write",
            dedupe_key="tms_write:stale-requeue",
            awb="DLVSTALE1",
            payload_json={"action_type": "reattempt", "payload": {}},
            status="processing",
            attempts=1,
            max_attempts=3,
            locked_at=stale_time,
            locked_by="worker-crashed",
            correlation_id="c2",
        )
    )
    # Expired lock at max_attempts - 1 -> dead_letter
    db_session.add(
        OutboxJob(
            job_type="tms_write",
            dedupe_key="tms_write:stale-dead",
            awb="DLVSTALE2",
            payload_json={"action_type": "reattempt", "payload": {}},
            status="processing",
            attempts=2,
            max_attempts=3,
            locked_at=stale_time,
            locked_by="worker-crashed-2",
            correlation_id="c3",
        )
    )
    db_session.commit()

    res = reclaim_stale_jobs(db_session, lock_timeout_seconds=120)
    assert res == {"requeued": 1, "dead_lettered": 1}

    fresh = db_session.execute(
        select(OutboxJob).where(OutboxJob.dedupe_key == "tms_write:fresh-lock")
    ).scalar_one()
    requeued = db_session.execute(
        select(OutboxJob).where(OutboxJob.dedupe_key == "tms_write:stale-requeue")
    ).scalar_one()
    dead = db_session.execute(
        select(OutboxJob).where(OutboxJob.dedupe_key == "tms_write:stale-dead")
    ).scalar_one()

    assert fresh.status == "processing"
    assert fresh.locked_by == "inline:active"

    assert requeued.status == "pending"
    assert requeued.attempts == 2
    assert requeued.locked_at is None
    assert requeued.locked_by is None

    assert dead.status == "dead_letter"
    assert dead.attempts == 3
    assert dead.locked_at is None
    assert dead.last_error == "STALE_LOCK_MAX_ATTEMPTS"


def test_eval_endpoints_complete_outbox_synchronously_before_returning(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.conversations import orchestrator as orch_mod

    fake = FakeTmsClient()
    fake.seed(awb="DLVEVAL_OUTBOX", language="en")
    monkeypatch.setattr(orch_mod, "HttpxTmsClient", lambda api_key, **kw: fake)
    monkeypatch.setattr(ConversationOrchestrator, "_execute_pending_action", ConversationOrchestrator._execute_pending_action)

    r_start = client.post(
        "/api/eval/conversations",
        json={"awb": "DLVEVAL_OUTBOX", "tms_api_key": "tms_eval_secret_key_001"},
    )
    assert r_start.status_code == 200
    body_start = r_start.json()
    assert set(body_start.keys()) == {"conversation_id", "messages"}
    cid = body_start["conversation_id"]

    r_turn1 = client.post(
        f"/api/eval/conversations/{cid}/messages",
        json={"text": "Please pay online via UPI link"},
    )
    assert r_turn1.status_code == 200
    assert set(r_turn1.json().keys()) == {"messages"}

    r_turn2 = client.post(
        f"/api/eval/conversations/{cid}/messages",
        json={"text": "Yes, confirm"},
    )
    assert r_turn2.status_code == 200
    body_turn2 = r_turn2.json()
    assert set(body_turn2.keys()) == {"messages"}
    assert "https://pay.dellivery.example/DLVEVAL_OUTBOX" in body_turn2["messages"][0]["text"]

    # Both TMS write-back and outbox job completion must already be persisted synchronously
    assert fake.shipments["DLVEVAL_OUTBOX"].payment_mode == "PREPAID_PENDING"
    with get_session_factory()() as db:
        job = db.execute(
            select(OutboxJob).where(OutboxJob.conversation_id == cid)
        ).scalar_one()
        op = db.execute(
            select(TmsOperation).where(TmsOperation.conversation_id == cid)
        ).scalar_one()
        assert job.status == "completed"
        assert job.completed_at is not None
        assert job.tms_operation_id == op.id
        assert op.status == "succeeded"


def test_embedded_worker_starts_and_stops_cleanly_in_lifespan(
    tmp_path: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time
    from pathlib import Path

    from app.core.config import get_settings
    from app.db.session import configure_database, init_db
    from app.main import create_app
    from tests.conftest import TEST_OPS_TOKEN

    db_file = Path(str(tmp_path)) / "embedded_worker.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("OPS_API_TOKEN", TEST_OPS_TOKEN)
    monkeypatch.setenv("ENABLE_EMBEDDED_WORKER", "true")
    monkeypatch.setenv("WORKER_POLL_INTERVAL_SECONDS", "0.2")
    monkeypatch.setenv("WORKER_NDR_POLL_INTERVAL_SECONDS", "0.0")
    get_settings.cache_clear()
    engine = configure_database(f"sqlite:///{db_file}")
    init_db(engine)

    with TestClient(create_app()) as tc:
        deadline = time.monotonic() + 5.0
        health = {}
        while time.monotonic() < deadline:
            health = tc.get("/api/health").json()
            if health.get("worker_last_heartbeat"):
                break
            time.sleep(0.15)
        assert health.get("worker_healthy") is True
        assert health.get("worker_status") == "running"
        assert health.get("worker_last_heartbeat") is not None

    with get_session_factory()() as db:
        status_row = db.execute(
            select(SyncCursor).where(SyncCursor.key == "worker_status")
        ).scalar_one_or_none()
        assert status_row is not None and status_row.value == "stopped"

    get_settings.cache_clear()

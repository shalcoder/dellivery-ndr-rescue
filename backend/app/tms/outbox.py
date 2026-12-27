from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.conversations.state_machine import ConversationState, assert_transition
from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import decrypt_secret
from app.db.models import AuditLog, Conversation, OutboxJob, Shipment, TimelineEvent, TmsOperation
from app.tms.client import HttpxTmsClient, TmsClientProtocol
from app.tms.operations import ENDPOINT_BY_ACTION, TmsOperationExecutor, compute_idempotency_key
from app.tms.schemas import TmsAmbiguousWriteError, TmsApiError, TmsShipment

logger = get_logger("tms.outbox")

OUTCOME_BY_ACTION: dict[str, str] = {
    "reattempt": "reattempt_scheduled",
    "address": "address_updated",
    "prepaid": "prepaid_pending",
    "rto": "rto_confirmed",
    "opt_out": "opt_out",
}


def _backoff_seconds(attempts: int) -> float:
    base = min(300.0, 5.0 * (2 ** max(1, attempts)))
    jitter = random.uniform(0.0, min(base * 0.25, 15.0))
    return round(base + jitter, 2)


def enqueue_tms_write_job(
    db: Session,
    *,
    awb: str,
    conversation_id: str | None,
    action_type: str,
    payload: dict[str, Any],
    outcome_label: str | None = None,
    correlation_id: str | None = None,
    claim_for_inline: bool = False,
    locked_by: str | None = None,
    max_attempts: int | None = None,
) -> tuple[TmsOperation, OutboxJob]:
    """
    Atomically create or reuse a TmsOperation and OutboxJob in the caller's DB transaction.
    When claim_for_inline=True, the OutboxJob is inserted or atomically claimed in
    status='processing' before commit so the background worker cannot race an inline flush.
    Plaintext TMS API keys are never persisted in OutboxJob.payload_json.
    """
    settings = get_settings()
    corr_id = correlation_id or uuid.uuid4().hex[:16]
    idem_key = compute_idempotency_key(awb, conversation_id, action_type, payload)
    dedupe_key = f"tms_write:{idem_key}"
    endpoint_path = ENDPOINT_BY_ACTION[action_type].format(awb=awb)
    resolved_outcome = outcome_label or OUTCOME_BY_ACTION.get(action_type, action_type)
    resolved_max_attempts = max_attempts or settings.worker_max_attempts
    now = datetime.now(timezone.utc)
    lock_owner = locked_by or f"inline:{corr_id}"

    op = db.execute(
        select(TmsOperation).where(TmsOperation.idempotency_key == idem_key)
    ).scalar_one_or_none()
    if op is None:
        op = TmsOperation(
            idempotency_key=idem_key,
            conversation_id=conversation_id,
            awb=awb,
            action_type=action_type,
            endpoint_path=endpoint_path,
            payload_json=payload,
            status="pending",
            attempts=0,
            correlation_id=corr_id,
        )
        db.add(op)
        db.flush()

    job = db.execute(
        select(OutboxJob).where(OutboxJob.dedupe_key == dedupe_key)
    ).scalar_one_or_none()
    if job is None:
        job = OutboxJob(
            job_type="tms_write",
            dedupe_key=dedupe_key,
            awb=awb,
            conversation_id=conversation_id,
            tms_operation_id=op.id,
            payload_json={
                "action_type": action_type,
                "payload": payload,
                "outcome_label": resolved_outcome,
            },
            status="processing" if claim_for_inline else "pending",
            attempts=0,
            max_attempts=resolved_max_attempts,
            available_at=now,
            locked_at=now if claim_for_inline else None,
            locked_by=lock_owner if claim_for_inline else None,
            correlation_id=corr_id,
        )
        db.add(job)
        db.flush()
    else:
        job.tms_operation_id = op.id
        if claim_for_inline and job.status in ("pending", "failed"):
            claimed = db.execute(
                update(OutboxJob)
                .where(OutboxJob.id == job.id, OutboxJob.status.in_(("pending", "failed")))
                .values(
                    status="processing",
                    locked_at=now,
                    locked_by=lock_owner,
                    updated_at=now,
                )
            )
            if claimed.rowcount == 1:
                db.refresh(job)

    return op, job


async def flush_outbox_job(
    db: Session,
    job: OutboxJob,
    client: TmsClientProtocol,
    *,
    executor: TmsOperationExecutor | None = None,
) -> tuple[TmsOperation, TmsShipment]:
    """
    Synchronously execute an inline-claimed OutboxJob for request-response endpoints.
    Updates OutboxJob status on completion, 4xx rejection, or ambiguous failure.
    """
    exec_ = executor or TmsOperationExecutor()
    data = dict(job.payload_json or {})
    action_type = str(data["action_type"])
    payload = dict(data.get("payload") or {})

    try:
        op, tms_shipment = await exec_.execute(
            db,
            client,
            awb=job.awb or "",
            conversation_id=job.conversation_id,
            action_type=action_type,
            payload=payload,
            correlation_id=job.correlation_id,
        )
    except TmsApiError as exc:
        now = datetime.now(timezone.utc)
        job.status = "failed"
        job.last_error = exc.error_code
        job.locked_at = None
        job.locked_by = None
        job.updated_at = now
        db.commit()
        raise
    except TmsAmbiguousWriteError as exc:
        now = datetime.now(timezone.utc)
        job.attempts += 1
        job.locked_at = None
        job.locked_by = None
        job.last_error = str(exc)[:500]
        job.updated_at = now
        if job.attempts < job.max_attempts:
            job.status = "pending"
            job.available_at = now + timedelta(seconds=_backoff_seconds(job.attempts))
        else:
            job.status = "dead_letter"
        db.commit()
        raise

    now = datetime.now(timezone.utc)
    job.tms_operation_id = op.id
    job.status = "completed"
    job.completed_at = now
    job.locked_at = None
    job.locked_by = None
    job.last_error = None
    job.updated_at = now
    db.commit()
    return op, tms_shipment


def claim_next_outbox_job(db: Session, worker_id: str) -> OutboxJob | None:
    """
    Claim the next available pending outbox job and commit the lock before returning.
    Uses SELECT ... FOR UPDATE SKIP LOCKED on PostgreSQL and an atomic conditional UPDATE on SQLite.
    """
    now = datetime.now(timezone.utc)
    dialect = db.bind.dialect.name if db.bind is not None else ""

    if dialect == "postgresql":
        stmt = (
            select(OutboxJob)
            .where(
                OutboxJob.job_type == "tms_write",
                OutboxJob.status == "pending",
                OutboxJob.available_at <= now,
            )
            .order_by(OutboxJob.available_at.asc(), OutboxJob.id.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        job = db.execute(stmt).scalar_one_or_none()
        if job is None:
            db.rollback()
            return None
        job.status = "processing"
        job.locked_at = now
        job.locked_by = worker_id
        job.updated_at = now
        db.commit()
        return job

    candidate_id = db.execute(
        select(OutboxJob.id)
        .where(
            OutboxJob.job_type == "tms_write",
            OutboxJob.status == "pending",
            OutboxJob.available_at <= now,
        )
        .order_by(OutboxJob.available_at.asc(), OutboxJob.id.asc())
        .limit(1)
    ).scalar_one_or_none()
    if candidate_id is None:
        return None

    res = db.execute(
        update(OutboxJob)
        .where(OutboxJob.id == candidate_id, OutboxJob.status == "pending")
        .values(
            status="processing",
            locked_at=now,
            locked_by=worker_id,
            updated_at=now,
        )
    )
    db.commit()
    if res.rowcount != 1:
        return None

    return db.execute(
        select(OutboxJob).where(OutboxJob.id == candidate_id, OutboxJob.locked_by == worker_id)
    ).scalar_one_or_none()


def reclaim_stale_jobs(db: Session, lock_timeout_seconds: int = 120) -> dict[str, int]:
    """Recover crashed/stalled processing jobs whose lock expired."""
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=lock_timeout_seconds)
    stale_jobs = db.execute(
        select(OutboxJob).where(
            OutboxJob.status == "processing",
            OutboxJob.locked_at.is_not(None),
            OutboxJob.locked_at < cutoff,
        )
    ).scalars().all()

    requeued = 0
    dead_lettered = 0
    for job in stale_jobs:
        job.attempts += 1
        job.locked_at = None
        job.locked_by = None
        job.updated_at = now
        if job.attempts < job.max_attempts:
            job.status = "pending"
            job.available_at = now
            requeued += 1
        else:
            job.status = "dead_letter"
            job.last_error = job.last_error or "STALE_LOCK_MAX_ATTEMPTS"
            dead_lettered += 1

    if stale_jobs:
        db.commit()
        logger.warning(
            "outbox_stale_jobs_reclaimed",
            requeued=requeued,
            dead_lettered=dead_lettered,
        )
    return {"requeued": requeued, "dead_lettered": dead_lettered}


def _resolve_tms_client_for_job(
    db: Session,
    job: OutboxJob,
    override_client: TmsClientProtocol | None = None,
) -> TmsClientProtocol:
    if override_client is not None:
        return override_client
    settings = get_settings()
    conv = (
        db.execute(select(Conversation).where(Conversation.id == job.conversation_id)).scalar_one_or_none()
        if job.conversation_id
        else None
    )
    shipment = (
        db.execute(select(Shipment).where(Shipment.awb == job.awb)).scalar_one_or_none()
        if job.awb
        else None
    )
    key = (
        (decrypt_secret(conv.tms_key_enc, settings.secret_key) if conv else None)
        or (decrypt_secret(shipment.tms_key_enc, settings.secret_key) if shipment else None)
        or settings.tms_api_key
    )
    if not key:
        raise ValueError("MISSING_TMS_API_KEY")
    return HttpxTmsClient(api_key=key)


async def process_outbox_job(
    db: Session,
    job: OutboxJob,
    *,
    executor: TmsOperationExecutor | None = None,
    tms_client: TmsClientProtocol | None = None,
) -> bool:
    """
    Execute a claimed OutboxJob inside the background worker.
    Safely resolves encrypted credentials at runtime, executes idempotent TMS write +
    reconciliation, and transitions Conversation to RESOLVED only from EXECUTING_TMS or
    ESCALATED_OPS (never overwriting OPTED_OUT or HUMAN_TAKEOVER).
    """
    if job.job_type != "tms_write":
        now = datetime.now(timezone.utc)
        job.status = "dead_letter"
        job.last_error = f"Unsupported job_type: {job.job_type}"
        job.locked_at = None
        job.locked_by = None
        job.updated_at = now
        db.commit()
        return False

    exec_ = executor or TmsOperationExecutor()
    data = dict(job.payload_json or {})
    action_type = str(data.get("action_type") or "")
    payload = dict(data.get("payload") or {})
    outcome_label = str(data.get("outcome_label") or OUTCOME_BY_ACTION.get(action_type, action_type))

    try:
        client = _resolve_tms_client_for_job(db, job, tms_client)
    except ValueError as exc:
        now = datetime.now(timezone.utc)
        job.status = "failed"
        job.last_error = str(exc)
        job.locked_at = None
        job.locked_by = None
        job.updated_at = now
        db.commit()
        logger.error("outbox_missing_tms_key", job_id=job.id, awb=job.awb)
        return False

    try:
        op, _ = await exec_.execute(
            db,
            client,
            awb=job.awb or "",
            conversation_id=job.conversation_id,
            action_type=action_type,
            payload=payload,
            correlation_id=job.correlation_id,
        )
    except TmsApiError as exc:
        now = datetime.now(timezone.utc)
        job.status = "failed"
        job.last_error = f"{exc.error_code}: {exc}"[:500]
        job.locked_at = None
        job.locked_by = None
        job.updated_at = now
        if exc.error_code == "OPTED_OUT" and job.conversation_id:
            conv = db.execute(
                select(Conversation).where(Conversation.id == job.conversation_id)
            ).scalar_one_or_none()
            if conv is not None and conv.state != ConversationState.OPTED_OUT.value:
                assert_transition(conv.state, ConversationState.OPTED_OUT)
                conv.state = ConversationState.OPTED_OUT.value
                conv.opted_out = True
                conv.outcome = "opt_out"
        db.commit()
        logger.warning(
            "worker_outbox_rejected",
            job_id=job.id,
            awb=job.awb,
            error_code=exc.error_code,
        )
        return False
    except TmsAmbiguousWriteError as exc:
        now = datetime.now(timezone.utc)
        job.attempts += 1
        job.locked_at = None
        job.locked_by = None
        job.last_error = str(exc)[:500]
        job.updated_at = now
        if job.attempts < job.max_attempts:
            job.status = "pending"
            job.available_at = now + timedelta(seconds=_backoff_seconds(job.attempts))
        else:
            job.status = "dead_letter"
        db.commit()
        logger.warning(
            "worker_outbox_ambiguous_retry",
            job_id=job.id,
            awb=job.awb,
            attempts=job.attempts,
            status=job.status,
        )
        return False
    except Exception as exc:
        now = datetime.now(timezone.utc)
        job.attempts += 1
        job.locked_at = None
        job.locked_by = None
        job.last_error = f"{type(exc).__name__}: {exc}"[:500]
        job.updated_at = now
        if job.attempts < job.max_attempts:
            job.status = "pending"
            job.available_at = now + timedelta(seconds=_backoff_seconds(job.attempts))
        else:
            job.status = "dead_letter"
        db.commit()
        logger.error(
            "worker_outbox_unexpected_error",
            job_id=job.id,
            awb=job.awb,
            error=type(exc).__name__,
        )
        return False

    now = datetime.now(timezone.utc)
    job.tms_operation_id = op.id
    job.status = "completed"
    job.completed_at = now
    job.locked_at = None
    job.locked_by = None
    job.last_error = None
    job.updated_at = now

    conv = (
        db.execute(select(Conversation).where(Conversation.id == job.conversation_id)).scalar_one_or_none()
        if job.conversation_id
        else None
    )
    shipment = (
        db.execute(select(Shipment).where(Shipment.awb == job.awb)).scalar_one_or_none()
        if job.awb
        else None
    )

    if conv is not None and conv.state in (
        ConversationState.EXECUTING_TMS.value,
        ConversationState.ESCALATED_OPS.value,
    ):
        assert_transition(conv.state, ConversationState.RESOLVED)
        conv.state = ConversationState.RESOLVED.value
        conv.outcome = outcome_label
        conv.resolved_at = now
        conv.pending_action_json = None
        if shipment is not None:
            shipment.outcome = outcome_label
            shipment.resolved_at = shipment.resolved_at or now
    elif conv is None and shipment is not None and not shipment.opted_out and action_type != "opt_out":
        shipment.outcome = shipment.outcome or outcome_label
        shipment.resolved_at = shipment.resolved_at or now

    if job.awb:
        db.add(
            TimelineEvent(
                awb=job.awb,
                conversation_id=job.conversation_id,
                source="system",
                event_type="WORKER_OUTBOX_COMPLETED",
                detail=f"action={action_type} op_id={op.id} status={op.status} idem={op.idempotency_key[:16]}",
                occurred_at=now,
            )
        )
    db.add(
        AuditLog(
            correlation_id=job.correlation_id,
            actor="worker",
            event="outbox_job_completed",
            resource_type="outbox_job",
            resource_id=str(job.id),
            metadata_json={"awb": job.awb, "action_type": action_type, "op_status": op.status},
        )
    )
    db.commit()
    logger.info(
        "worker_outbox_completed",
        job_id=job.id,
        awb=job.awb,
        action_type=action_type,
        op_status=op.status,
    )
    return True

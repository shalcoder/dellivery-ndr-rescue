from __future__ import annotations

import hmac
import json
import statistics
import time
from collections import deque
from datetime import date, datetime, timezone
from datetime import time as dt_time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.api.schemas import (
    BrandPolicyUpdateRequest,
    OpsReplyRequest,
    PollTmsRequest,
    SandboxSeedRequest,
    SendCustomerMessageRequest,
    StartConversationRequest,
    TakeoverRequest,
)
from app.conversations.orchestrator import ConversationOrchestrator
from app.core.config import get_settings
from app.core.dates import allowed_reattempt_dates, format_date_human, today_ist
from app.core.privacy import mask_address
from app.core.security import decrypt_secret, encrypt_secret, hash_api_key
from app.db.models import (
    BrandPolicy,
    Conversation,
    OutboxJob,
    Shipment,
    SyncCursor,
    TimelineEvent,
    TmsOperation,
)
from app.db.session import get_db
from app.tms.client import HttpxTmsClient
from app.tms.operations import poll_open_ndrs, upsert_shipment_from_tms
from app.tms.rate_limiter import DatabaseSlidingWindowRateLimiter, get_shared_rate_limiter
from app.tms.schemas import TmsApiError, TmsNdrEvent

router = APIRouter(prefix="/api", tags=["operations"])
orchestrator = ConversationOrchestrator()

_ops_rate_buckets: dict[str, deque[float]] = {}
_OPS_MUTATION_RPM = 120


def _verify_ops_auth(authorization: str | None = Header(default=None)) -> None:
    """Fail-closed Bearer authentication for operations endpoints."""
    settings = get_settings()
    token = settings.ops_api_token.strip()
    judge_token = settings.judge_ops_token.strip()
    judge_expires_raw = settings.judge_ops_token_expires_at.strip()

    if not token and not judge_token:
        raise HTTPException(
            status_code=401,
            detail="Operations API token is not configured",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing operator token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    presented = authorization[7:].strip()
    if not presented:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing operator token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    presented_bytes = presented.encode("utf-8")
    if token and hmac.compare_digest(presented_bytes, token.encode("utf-8")):
        return

    if judge_token and judge_expires_raw:
        try:
            expires_at = datetime.fromisoformat(judge_expires_raw.replace("Z", "+00:00"))
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
        except ValueError:
            expires_at = None
        if (
            expires_at is not None
            and datetime.now(timezone.utc) <= expires_at
            and hmac.compare_digest(presented_bytes, judge_token.encode("utf-8"))
        ):
            return

    raise HTTPException(
        status_code=401,
        detail="Invalid or missing operator token",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _ops_mutation_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    bucket = _ops_rate_buckets.setdefault(client_ip, deque())
    cutoff = now - 60.0
    while bucket and bucket[0] <= cutoff:
        bucket.popleft()
    if len(bucket) >= _OPS_MUTATION_RPM:
        raise HTTPException(status_code=429, detail="Rate limit exceeded for operations mutation")
    bucket.append(now)


def _serialize_shipment(s: Shipment, latest_conv: Conversation | None = None) -> dict[str, Any]:
    return {
        "awb": s.awb,
        "ndr_id": s.ndr_id,
        "brand": s.brand,
        "reason_code": s.reason_code,
        "courier_remark": s.courier_remark,
        "attempt_no": s.attempt_no,
        "attempted_at": s.attempted_at.isoformat() if s.attempted_at else None,
        "payment_mode": s.payment_mode,
        "cod_amount": s.cod_amount,
        "items": s.items_json,
        "customer_name": s.customer_name,
        "customer_phone_masked": s.customer_phone_masked,
        "address": {
            "line1": s.address_line1,
            "landmark": s.address_landmark,
            "city": s.address_city,
            "pincode": s.address_pincode,
            "masked": mask_address(s.address_line1, s.address_city, s.address_pincode),
        },
        "tms_status": s.tms_status,
        "next_attempt": (
            {"date": s.next_attempt_date, "slot": s.next_attempt_slot}
            if s.next_attempt_date
            else None
        ),
        "payment_link": s.payment_link,
        "opted_out": s.opted_out,
        "human_takeover": s.human_takeover,
        "outcome": s.outcome,
        "preferred_language": latest_conv.language if latest_conv else (s.preferred_language or "en"),
        "conversation_id": latest_conv.id if latest_conv else None,
        "conversation_state": latest_conv.state if latest_conv else "UNCONTACTED",
        "reminder_count": latest_conv.reminder_count if latest_conv else 0,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        "resolved_at": s.resolved_at.isoformat() if s.resolved_at else None,
    }


def _serialize_conversation(conv: Conversation, shipment: Shipment | None = None) -> dict[str, Any]:
    return {
        "conversation_id": conv.id,
        "awb": conv.awb,
        "channel": conv.channel,
        "language": conv.language,
        "state": conv.state,
        "reason_code": conv.reason_code,
        "pending_action": conv.pending_action_json,
        "collected_data": conv.collected_data_json,
        "reminder_count": conv.reminder_count,
        "human_takeover": conv.human_takeover,
        "takeover_by": conv.takeover_by,
        "opted_out": conv.opted_out,
        "outcome": conv.outcome,
        "is_eval": conv.is_eval,
        "created_at": conv.created_at.isoformat() if conv.created_at else None,
        "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
        "resolved_at": conv.resolved_at.isoformat() if conv.resolved_at else None,
        "shipment": _serialize_shipment(shipment, conv) if shipment else None,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "text": m.text,
                "metadata": m.metadata_json,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in conv.messages
        ],
        "tms_operations": [
            {
                "id": op.id,
                "idempotency_key": op.idempotency_key,
                "action_type": op.action_type,
                "endpoint_path": op.endpoint_path,
                "payload": op.payload_json,
                "status": op.status,
                "attempts": op.attempts,
                "last_http_status": op.last_http_status,
                "last_error_code": op.last_error_code,
                "correlation_id": op.correlation_id,
                "created_at": op.created_at.isoformat() if op.created_at else None,
                "completed_at": op.completed_at.isoformat() if op.completed_at else None,
            }
            for op in conv.tms_operations
        ],
    }


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
        try:
            db.rollback()
        except Exception:
            pass

    rate_limiter_backend = (
        "database"
        if isinstance(get_shared_rate_limiter(), DatabaseSlidingWindowRateLimiter)
        else "memory"
    )

    outbox_pending: int | None = None
    outbox_failed: int | None = None
    outbox_dead_letter: int | None = None
    worker_last_heartbeat: str | None = None
    worker_last_success: str | None = None
    worker_status: str = "unknown"
    worker_healthy: bool = False
    schema_ok = True
    if db_ok:
        try:
            status_counts = dict(
                db.execute(select(OutboxJob.status, func.count(OutboxJob.id)).group_by(OutboxJob.status)).all()
            )
            outbox_pending = int(status_counts.get("pending", 0))
            outbox_failed = int(status_counts.get("failed", 0))
            outbox_dead_letter = int(status_counts.get("dead_letter", 0))
            cursors = dict(
                db.execute(
                    select(SyncCursor.key, SyncCursor.value).where(
                        SyncCursor.key.in_(
                            ("worker_heartbeat", "worker_last_success", "worker_status")
                        )
                    )
                ).all()
            )
            worker_last_heartbeat = cursors.get("worker_heartbeat")
            worker_last_success = cursors.get("worker_last_success")
            worker_status = cursors.get("worker_status") or ("running" if worker_last_heartbeat else "not_started")
            if worker_last_heartbeat:
                try:
                    hb_dt = datetime.fromisoformat(worker_last_heartbeat.replace("Z", "+00:00"))
                    if hb_dt.tzinfo is None:
                        hb_dt = hb_dt.replace(tzinfo=timezone.utc)
                    age_s = (datetime.now(timezone.utc) - hb_dt).total_seconds()
                    worker_healthy = age_s <= settings.worker_heartbeat_stale_seconds
                    if not worker_healthy and worker_status == "running":
                        worker_status = "stale"
                except ValueError:
                    worker_healthy = False
                    worker_status = "unknown"
        except Exception:
            schema_ok = False
            outbox_pending = None
            outbox_failed = None
            outbox_dead_letter = None
            worker_last_heartbeat = None
            worker_last_success = None
            worker_status = "unknown"
            worker_healthy = False
            try:
                db.rollback()
            except Exception:
                pass

    healthy = db_ok and schema_ok
    return {
        "status": "ok" if healthy else "degraded",
        "database": "connected" if db_ok else "error",
        "environment": settings.app_env,
        "eval_endpoints_enabled": settings.enable_eval_endpoints,
        "llm_provider": settings.llm_provider,
        "tms_rate_limit_rpm": settings.tms_rate_limit_rpm,
        "today_ist": today_ist().isoformat(),
        "rate_limiter_backend": rate_limiter_backend,
        "outbox_pending": outbox_pending,
        "outbox_failed": outbox_failed,
        "outbox_dead_letter": outbox_dead_letter,
        "worker_last_heartbeat": worker_last_heartbeat,
        "worker_last_success": worker_last_success,
        "worker_status": worker_status,
        "worker_healthy": worker_healthy,
    }


@router.get("/meta/dates")
def meta_dates() -> dict[str, Any]:
    valid = allowed_reattempt_dates()
    return {
        "today_ist": today_ist().isoformat(),
        "allowed_dates": [
            {"date": d.isoformat(), "label": format_date_human(d), "weekday": d.strftime("%A")}
            for d in valid
        ],
        "slots": ["morning", "afternoon", "evening"],
    }


@router.get("/metrics", dependencies=[Depends(_verify_ops_auth)])
def get_metrics(db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    total_shipments = db.scalar(select(func.count(Shipment.id))) or 0
    contacted_count = db.scalar(select(func.count(func.distinct(Conversation.awb)))) or 0

    outcomes = dict(
        db.execute(
            select(Shipment.outcome, func.count(Shipment.id))
            .where(Shipment.outcome.is_not(None))
            .group_by(Shipment.outcome)
        ).all()
    )
    reattempt_scheduled = outcomes.get("reattempt_scheduled", 0)
    address_updated = outcomes.get("address_updated", 0)
    prepaid_pending = outcomes.get("prepaid_pending", 0)
    rto_confirmed = outcomes.get("rto_confirmed", 0)
    opted_out = outcomes.get("opt_out", 0)
    closed_politely = outcomes.get("close_politely", 0)
    delivered_count = db.scalar(
        select(func.count(Shipment.id)).where(Shipment.tms_status == "DELIVERED")
    ) or 0

    # Distinguish scheduled/actioned from delivered and truly rescued!
    actionable_rescues = reattempt_scheduled + address_updated + prepaid_pending
    resolved_count = (
        actionable_rescues + rto_confirmed + opted_out + closed_politely + delivered_count
    )
    rescued_pct = round((actionable_rescues / contacted_count) * 100, 1) if contacted_count else 0.0

    # Median time to resolve in minutes (from conversation created_at -> resolved_at)
    resolved_convs = db.execute(
        select(Conversation.created_at, Conversation.resolved_at).where(
            Conversation.resolved_at.is_not(None)
        )
    ).all()
    durations_min = [
        max(0.0, (r_at - c_at).total_seconds() / 60.0)
        for c_at, r_at in resolved_convs
        if c_at and r_at
    ]
    median_ttr_min = round(statistics.median(durations_min), 2) if durations_min else None

    # TMS operation health
    op_counts = dict(
        db.execute(
            select(TmsOperation.status, func.count(TmsOperation.id)).group_by(TmsOperation.status)
        ).all()
    )
    reconciled_ops = op_counts.get("reconciled_succeeded", 0)

    # Breakdowns
    by_reason = dict(
        db.execute(
            select(Shipment.reason_code, func.count(Shipment.id)).group_by(Shipment.reason_code)
        ).all()
    )
    by_brand = dict(
        db.execute(
            select(Shipment.brand, func.count(Shipment.id)).group_by(Shipment.brand)
        ).all()
    )
    by_language = dict(
        db.execute(
            select(Conversation.language, func.count(Conversation.id)).group_by(Conversation.language)
        ).all()
    )

    # Unit economics (transparently labeled as estimated for non-delivered rescues)
    total_contact_cost = round(contacted_count * settings.cost_per_contact_inr, 2)
    est_saved_rto_count = round(actionable_rescues * settings.reattempt_delivery_success_rate, 2)
    avoided_rto_cost = round(est_saved_rto_count * settings.avg_rto_cost_inr, 2)
    cost_per_rescued = (
        round(total_contact_cost / actionable_rescues, 2) if actionable_rescues else None
    )

    return {
        "total_shipments": total_shipments,
        "contacted_count": contacted_count,
        "resolved_count": resolved_count,
        "reattempt_scheduled": reattempt_scheduled,
        "address_updated": address_updated,
        "prepaid_pending": prepaid_pending,
        "rto_confirmed": rto_confirmed,
        "opted_out": opted_out,
        "closed_politely": closed_politely,
        "delivered_count": delivered_count,
        "actionable_rescues": actionable_rescues,
        "rescued_pct": rescued_pct,
        "median_time_to_resolve_min": median_ttr_min,
        "tms_operations": op_counts,
        "reconciled_writes": reconciled_ops,
        "by_reason": by_reason,
        "by_brand": by_brand,
        "by_language": by_language,
        "economics": {
            "cost_per_contact_inr": settings.cost_per_contact_inr,
            "total_contact_cost_inr": total_contact_cost,
            "cost_per_rescued_inr": cost_per_rescued,
            "assumed_delivery_success_rate": settings.reattempt_delivery_success_rate,
            "avg_rto_cost_inr": settings.avg_rto_cost_inr,
            "estimated_avoided_rto_inr": avoided_rto_cost,
            "estimated_net_savings_inr": round(avoided_rto_cost - total_contact_cost, 2),
        },
        "metric_note": "actionable_rescues counts customer-confirmed TMS actions (reattempt scheduled, address updated, prepaid link sent); delivered_count counts only TMS status DELIVERED.",
    }


@router.get("/shipments", dependencies=[Depends(_verify_ops_auth)])
def list_shipments(
    search: str | None = Query(default=None),
    reason_code: str | None = Query(default=None),
    brand: str | None = Query(default=None),
    state: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    # Resolve the single latest conversation per AWB in SQL using a window function
    # (portable across both SQLite 3.25+ and PostgreSQL).
    ranked_convs = (
        select(
            Conversation.id.label("conv_id"),
            Conversation.awb.label("conv_awb"),
            Conversation.state.label("conv_state"),
            func.row_number()
            .over(
                partition_by=Conversation.awb,
                order_by=(Conversation.updated_at.desc(), Conversation.id.desc()),
            )
            .label("rn"),
        )
    ).subquery()

    latest_conv_sq = (
        select(
            ranked_convs.c.conv_id,
            ranked_convs.c.conv_awb,
            ranked_convs.c.conv_state,
        )
        .where(ranked_convs.c.rn == 1)
        .subquery()
    )

    stmt = select(Shipment, latest_conv_sq.c.conv_id).outerjoin(
        latest_conv_sq, Shipment.awb == latest_conv_sq.c.conv_awb
    )

    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Shipment.awb.ilike(like),
                Shipment.brand.ilike(like),
                Shipment.address_city.ilike(like),
                Shipment.customer_name.ilike(like),
                Shipment.customer_phone_masked.ilike(like),
            )
        )
    if reason_code:
        stmt = stmt.where(Shipment.reason_code == reason_code)
    if brand:
        stmt = stmt.where(Shipment.brand == brand)
    if outcome:
        stmt = stmt.where(Shipment.outcome == outcome)
    if state:
        effective_state = func.coalesce(latest_conv_sq.c.conv_state, "UNCONTACTED")
        stmt = stmt.where(effective_state == state.strip())

    if date_from:
        try:
            d_from = date.fromisoformat(date_from.strip())
            dt_from = datetime.combine(d_from, dt_time.min, tzinfo=timezone.utc)
            stmt = stmt.where(func.coalesce(Shipment.attempted_at, Shipment.created_at) >= dt_from)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid date_from (expected YYYY-MM-DD)") from exc
    if date_to:
        try:
            d_to = date.fromisoformat(date_to.strip())
            dt_to = datetime.combine(d_to, dt_time.max, tzinfo=timezone.utc)
            stmt = stmt.where(func.coalesce(Shipment.attempted_at, Shipment.created_at) <= dt_to)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid date_to (expected YYYY-MM-DD)") from exc

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(
        stmt.order_by(Shipment.updated_at.desc(), Shipment.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).all()

    conv_ids = [cid for _, cid in rows if cid is not None]
    conv_map: dict[str, Conversation] = {}
    if conv_ids:
        convs = db.execute(select(Conversation).where(Conversation.id.in_(conv_ids))).scalars().all()
        conv_map = {c.id: c for c in convs}

    items = [_serialize_shipment(s, conv_map.get(cid) if cid else None) for s, cid in rows]

    # Filter options
    brands = [b for b in db.execute(select(Shipment.brand).distinct().order_by(Shipment.brand)).scalars().all()]
    return {
        "data": items,
        "page": page,
        "per_page": per_page,
        "total": total,
        "brands": brands,
    }


@router.get("/shipments/{awb}", dependencies=[Depends(_verify_ops_auth)])
def get_shipment_detail(awb: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    shipment = db.execute(select(Shipment).where(Shipment.awb == awb)).scalar_one_or_none()
    if shipment is None:
        raise HTTPException(status_code=404, detail="Shipment not found")

    convs = db.execute(
        select(Conversation).where(Conversation.awb == awb).order_by(Conversation.created_at.desc())
    ).scalars().all()
    timeline = db.execute(
        select(TimelineEvent).where(TimelineEvent.awb == awb).order_by(TimelineEvent.occurred_at.asc())
    ).scalars().all()
    ops = db.execute(
        select(TmsOperation).where(TmsOperation.awb == awb).order_by(TmsOperation.created_at.asc())
    ).scalars().all()

    latest_conv = convs[0] if convs else None
    return {
        "shipment": _serialize_shipment(shipment, latest_conv),
        "conversations": [_serialize_conversation(c) for c in convs],
        "timeline": [
            {
                "id": t.id,
                "source": t.source,
                "event_type": t.event_type,
                "detail": t.detail,
                "occurred_at": t.occurred_at.isoformat() if t.occurred_at else None,
            }
            for t in timeline
        ],
        "tms_operations": [
            {
                "id": op.id,
                "idempotency_key": op.idempotency_key,
                "action_type": op.action_type,
                "endpoint_path": op.endpoint_path,
                "payload": op.payload_json,
                "status": op.status,
                "attempts": op.attempts,
                "last_http_status": op.last_http_status,
                "last_error_code": op.last_error_code,
                "correlation_id": op.correlation_id,
                "created_at": op.created_at.isoformat() if op.created_at else None,
                "completed_at": op.completed_at.isoformat() if op.completed_at else None,
            }
            for op in ops
        ],
    }


@router.post("/shipments/{awb}/sync", dependencies=[Depends(_verify_ops_auth)])
async def sync_shipment(awb: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    shipment = db.execute(select(Shipment).where(Shipment.awb == awb)).scalar_one_or_none()
    if shipment is None:
        raise HTTPException(status_code=404, detail="Shipment not found")
    key = decrypt_secret(shipment.tms_key_enc, settings.secret_key) or settings.tms_api_key
    if not key:
        raise HTTPException(status_code=400, detail="No TMS API key configured for this shipment")
    client = HttpxTmsClient(api_key=key)
    try:
        latest = await client.get_shipment(awb)
    except TmsApiError as exc:
        raise HTTPException(status_code=502, detail=f"TMS sync failed: {exc.error_code}") from exc
    upsert_shipment_from_tms(db, tms_shipment=latest)
    db.commit()
    return {"synced": True, "awb": awb, "tms_status": latest.status}


@router.post("/tms/poll", dependencies=[Depends(_verify_ops_auth), Depends(_ops_mutation_rate_limit)])
async def poll_tms(payload: PollTmsRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    key = (payload.tms_api_key or "").strip() or settings.tms_api_key
    if not key:
        raise HTTPException(status_code=400, detail="Provide tms_api_key or configure TMS_API_KEY")
    client = HttpxTmsClient(api_key=key)
    try:
        result = await poll_open_ndrs(
            db,
            client,
            max_pages=payload.max_pages,
            per_page=payload.per_page,
            tms_key_hash=hash_api_key(key),
            tms_key_enc=encrypt_secret(key, settings.secret_key),
        )
    except TmsApiError as exc:
        raise HTTPException(status_code=502, detail=f"TMS poll failed: {exc.error_code}") from exc
    return result


@router.post("/sandbox/seed", dependencies=[Depends(_verify_ops_auth), Depends(_ops_mutation_rate_limit)])
async def seed_sandbox_ndr(payload: SandboxSeedRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    key = (payload.tms_api_key or "").strip() or settings.tms_api_key
    if not key:
        raise HTTPException(status_code=400, detail="Provide tms_api_key or configure TMS_API_KEY")
    client = HttpxTmsClient(api_key=key)
    try:
        ndr = await client.create_sandbox_ndr(
            reason_code=payload.reason_code,
            language=payload.language,
            customer_name=payload.customer_name,
        )
    except TmsApiError as exc:
        raise HTTPException(status_code=502, detail=f"Sandbox NDR creation failed: {exc.error_code}") from exc

    upsert_shipment_from_tms(
        db,
        ndr=ndr,
        tms_key_hash=hash_api_key(key),
        tms_key_enc=encrypt_secret(key, settings.secret_key),
    )
    db.commit()

    conv_data = None
    if payload.start_chat:
        conv_data = await orchestrator.start_conversation(
            db,
            awb=ndr.awb,
            tms_api_key=key,
            tms_client=client,
            channel="whatsapp_web",
        )
    return {"awb": ndr.awb, "ndr_id": ndr.ndr_id, "conversation": conv_data}


@router.post("/conversations")
async def start_conversation(payload: StartConversationRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    shipment = db.execute(select(Shipment).where(Shipment.awb == payload.awb)).scalar_one_or_none()
    key = (
        (payload.tms_api_key or "").strip()
        or (decrypt_secret(shipment.tms_key_enc, settings.secret_key) if shipment else None)
        or settings.tms_api_key
    )
    if not key:
        raise HTTPException(status_code=400, detail="No TMS API key provided or configured")
    try:
        return await orchestrator.start_conversation(
            db,
            awb=payload.awb.strip(),
            tms_api_key=key,
            channel=payload.channel,
        )
    except TmsApiError as exc:
        raise HTTPException(status_code=502, detail=f"TMS error: {exc.error_code}") from exc


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    conv = db.execute(select(Conversation).where(Conversation.id == conversation_id)).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    shipment = db.execute(select(Shipment).where(Shipment.awb == conv.awb)).scalar_one()
    return _serialize_conversation(conv, shipment)


@router.post("/conversations/{conversation_id}/messages")
async def send_customer_message(
    conversation_id: str,
    payload: SendCustomerMessageRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return await orchestrator.handle_customer_message(
            db,
            conversation_id=conversation_id,
            text=payload.text,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Conversation not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/conversations/{conversation_id}/reminder", dependencies=[Depends(_verify_ops_auth), Depends(_ops_mutation_rate_limit)])
def send_reminder(conversation_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return orchestrator.send_reminder(db, conversation_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Conversation not found") from exc


@router.post("/conversations/{conversation_id}/takeover", dependencies=[Depends(_verify_ops_auth)])
def takeover_conversation(
    conversation_id: str,
    payload: TakeoverRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        conv = orchestrator.takeover(db, conversation_id, payload.operator)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Conversation not found") from exc
    return {"conversation_id": conv.id, "human_takeover": conv.human_takeover, "state": conv.state}


@router.post("/conversations/{conversation_id}/release", dependencies=[Depends(_verify_ops_auth)])
def release_conversation(
    conversation_id: str,
    payload: TakeoverRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        conv = orchestrator.release(db, conversation_id, payload.operator)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Conversation not found") from exc
    return {"conversation_id": conv.id, "human_takeover": conv.human_takeover, "state": conv.state}


@router.post("/conversations/{conversation_id}/ops-reply", dependencies=[Depends(_verify_ops_auth), Depends(_ops_mutation_rate_limit)])
def ops_reply(
    conversation_id: str,
    payload: OpsReplyRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return orchestrator.send_ops_reply(db, conversation_id, payload.operator, payload.text)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Conversation not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/pincodes/{pincode}")
async def check_pincode_serviceability(pincode: str) -> dict[str, Any]:
    settings = get_settings()
    clean = pincode.strip()
    if not (clean.isdigit() and len(clean) == 6):
        return {"pincode": clean, "valid": False, "serviceable": False, "source": "local_validator"}
    if not settings.tms_api_key:
        return {"pincode": clean, "valid": True, "serviceable": None, "source": "no_tms_key"}
    client = HttpxTmsClient(api_key=settings.tms_api_key)
    try:
        res = await client.check_pincode(clean)
        return {**res.model_dump(), "source": "tms"}
    except TmsApiError as exc:
        raise HTTPException(status_code=502, detail=f"Pincode check failed: {exc.error_code}") from exc


@router.post("/webhooks/tms")
def receive_tms_webhook(payload: dict[str, Any], db: Session = Depends(get_db)) -> dict[str, Any]:
    """Idempotent receiver for TMS ndr.created webhook events."""
    event_data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    try:
        ndr = TmsNdrEvent.model_validate(event_data)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid ndr.created webhook payload") from exc
    upsert_shipment_from_tms(db, ndr=ndr)
    db.commit()
    return {"accepted": True, "awb": ndr.awb}


@router.get("/ops/outbox", dependencies=[Depends(_verify_ops_auth)])
def list_outbox_jobs(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    counts = dict(
        db.execute(select(OutboxJob.status, func.count(OutboxJob.id)).group_by(OutboxJob.status)).all()
    )
    stmt = select(OutboxJob)
    if status:
        stmt = stmt.where(OutboxJob.status == status.strip())
    jobs = db.execute(stmt.order_by(OutboxJob.updated_at.desc(), OutboxJob.id.desc()).limit(limit)).scalars().all()
    return {
        "counts": counts,
        "jobs": [
            {
                "id": j.id,
                "job_type": j.job_type,
                "dedupe_key": j.dedupe_key,
                "awb": j.awb,
                "conversation_id": j.conversation_id,
                "tms_operation_id": j.tms_operation_id,
                "status": j.status,
                "attempts": j.attempts,
                "max_attempts": j.max_attempts,
                "available_at": j.available_at.isoformat() if j.available_at else None,
                "locked_by": j.locked_by,
                "last_error": j.last_error,
                "correlation_id": j.correlation_id,
                "created_at": j.created_at.isoformat() if j.created_at else None,
                "updated_at": j.updated_at.isoformat() if j.updated_at else None,
                "completed_at": j.completed_at.isoformat() if j.completed_at else None,
            }
            for j in jobs
        ],
    }


@router.get("/ops/brands/policies", dependencies=[Depends(_verify_ops_auth)])
def list_brand_policies(db: Session = Depends(get_db)) -> dict[str, Any]:
    shipment_brands = {
        b for b in db.execute(select(Shipment.brand).distinct()).scalars().all() if b
    }
    rows = {
        p.brand: p for p in db.execute(select(BrandPolicy)).scalars().all()
    }
    all_brands = sorted(shipment_brands | set(rows.keys()))
    policies = []
    for brand in all_brands:
        p = rows.get(brand)
        if p is None:
            policies.append(
                {
                    "brand": brand,
                    "default_language": "en",
                    "allowed_slots": ["morning", "afternoon", "evening"],
                    "reminder_enabled": True,
                    "is_custom": False,
                    "updated_at": None,
                }
            )
        else:
            policies.append(
                {
                    "brand": p.brand,
                    "default_language": p.default_language,
                    "allowed_slots": list(p.allowed_slots_json or ["morning", "afternoon", "evening"]),
                    "reminder_enabled": bool(p.reminder_enabled),
                    "is_custom": True,
                    "updated_at": p.updated_at.isoformat() if p.updated_at else None,
                }
            )
    return {"policies": policies}


@router.put("/ops/brands/{brand}/policy", dependencies=[Depends(_verify_ops_auth), Depends(_ops_mutation_rate_limit)])
def update_brand_policy(
    brand: str,
    payload: BrandPolicyUpdateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    clean_brand = brand.strip()
    if not clean_brand:
        raise HTTPException(status_code=400, detail="Brand name is required")
    deduped_slots = list(dict.fromkeys(payload.allowed_slots))
    now = datetime.now(timezone.utc)
    policy = db.execute(select(BrandPolicy).where(BrandPolicy.brand == clean_brand)).scalar_one_or_none()
    if policy is None:
        policy = BrandPolicy(
            brand=clean_brand,
            default_language=payload.default_language,
            allowed_slots_json=deduped_slots,
            reminder_enabled=payload.reminder_enabled,
            updated_at=now,
        )
        db.add(policy)
    else:
        policy.default_language = payload.default_language
        policy.allowed_slots_json = deduped_slots
        policy.reminder_enabled = payload.reminder_enabled
        policy.updated_at = now
    db.commit()
    return {
        "brand": policy.brand,
        "default_language": policy.default_language,
        "allowed_slots": list(policy.allowed_slots_json),
        "reminder_enabled": bool(policy.reminder_enabled),
        "is_custom": True,
        "updated_at": policy.updated_at.isoformat() if policy.updated_at else None,
    }


@router.get("/ops/eval-report", dependencies=[Depends(_verify_ops_auth)])
def get_eval_report() -> dict[str, Any]:
    candidates = [
        Path(__file__).resolve().parents[1] / "eval_harness" / "eval_report.json",
        Path(__file__).resolve().parents[3] / "docs" / "eval_report.json",
    ]
    for report_path in candidates:
        if report_path.exists():
            return json.loads(report_path.read_text(encoding="utf-8"))
    raise HTTPException(status_code=404, detail="Evaluation report not yet generated")

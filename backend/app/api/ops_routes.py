from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from app.api.schemas import (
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
from app.db.models import Conversation, OutboxJob, Shipment, SyncCursor, TimelineEvent, TmsOperation
from app.db.session import get_db
from app.tms.client import HttpxTmsClient
from app.tms.operations import poll_open_ndrs, upsert_shipment_from_tms
from app.tms.rate_limiter import DatabaseSlidingWindowRateLimiter, get_shared_rate_limiter
from app.tms.schemas import TmsApiError, TmsNdrEvent

router = APIRouter(prefix="/api", tags=["operations"])
orchestrator = ConversationOrchestrator()


def _verify_ops_auth(authorization: str | None = Header(default=None)) -> None:
    token = get_settings().ops_api_token.strip()
    if not token:
        return
    if not authorization or authorization != f"Bearer {token}":
        raise HTTPException(status_code=401, detail="Invalid or missing operator token")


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
    worker_last_heartbeat: str | None = None
    schema_ok = True
    if db_ok:
        try:
            outbox_pending = (
                db.scalar(
                    select(func.count(OutboxJob.id)).where(OutboxJob.status == "pending")
                )
                or 0
            )
            cursor = db.execute(
                select(SyncCursor).where(SyncCursor.key == "worker_heartbeat")
            ).scalar_one_or_none()
            worker_last_heartbeat = cursor.value if cursor is not None else None
        except Exception:
            schema_ok = False
            outbox_pending = None
            worker_last_heartbeat = None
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
        "worker_last_heartbeat": worker_last_heartbeat,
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
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(Shipment)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Shipment.awb.ilike(like),
                Shipment.brand.ilike(like),
                Shipment.address_city.ilike(like),
                Shipment.customer_name.ilike(like),
            )
        )
    if reason_code:
        stmt = stmt.where(Shipment.reason_code == reason_code)
    if brand:
        stmt = stmt.where(Shipment.brand == brand)
    if outcome:
        stmt = stmt.where(Shipment.outcome == outcome)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(
        stmt.order_by(Shipment.updated_at.desc()).offset((page - 1) * per_page).limit(per_page)
    ).scalars().all()

    items: list[dict[str, Any]] = []
    for s in rows:
        latest_conv = db.execute(
            select(Conversation)
            .where(Conversation.awb == s.awb)
            .order_by(Conversation.updated_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if state:
            cur_state = latest_conv.state if latest_conv else "UNCONTACTED"
            if cur_state != state:
                continue
        items.append(_serialize_shipment(s, latest_conv))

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


@router.post("/tms/poll", dependencies=[Depends(_verify_ops_auth)])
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


@router.post("/sandbox/seed", dependencies=[Depends(_verify_ops_auth)])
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


@router.post("/conversations/{conversation_id}/reminder", dependencies=[Depends(_verify_ops_auth)])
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


@router.post("/conversations/{conversation_id}/ops-reply", dependencies=[Depends(_verify_ops_auth)])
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

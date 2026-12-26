from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.privacy import hash_pii, mask_phone
from app.db.models import Shipment, SyncCursor, TimelineEvent, TmsOperation
from app.tms.client import TmsClientProtocol
from app.tms.schemas import (
    TmsAmbiguousWriteError,
    TmsApiError,
    TmsNdrEvent,
    TmsShipment,
    normalize_reason_code,
)

logger = get_logger("tms.operations")

ENDPOINT_BY_ACTION = {
    "reattempt": "/v1/shipments/{awb}/reattempt",
    "address": "/v1/shipments/{awb}/address",
    "prepaid": "/v1/shipments/{awb}/payment-mode",
    "rto": "/v1/shipments/{awb}/rto",
    "opt_out": "/v1/shipments/{awb}/opt-out",
}


def compute_idempotency_key(
    awb: str,
    conversation_id: str | None,
    action_type: str,
    payload: dict[str, Any],
) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    raw = f"{awb}|{conversation_id or 'ops'}|{action_type}|{canonical}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:28]
    return f"dlv-{action_type}-{digest}"


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _matches_expected_state(action_type: str, payload: dict[str, Any], shipment: TmsShipment) -> bool:
    if action_type == "reattempt":
        return (
            shipment.status == "REATTEMPT_SCHEDULED"
            and shipment.next_attempt is not None
            and shipment.next_attempt.date == payload.get("date")
            and shipment.next_attempt.slot == payload.get("slot")
        )
    if action_type == "address":
        return (
            shipment.address.pincode == payload.get("pincode")
            and (shipment.address.line1 or "").strip() == str(payload.get("line1") or "").strip()
            and (shipment.address.landmark or "").strip() == str(payload.get("landmark") or "").strip()
        )
    if action_type == "prepaid":
        return shipment.payment_mode == "PREPAID_PENDING" or bool(shipment.payment_link)
    if action_type == "rto":
        return shipment.status == "RTO_CONFIRMED"
    if action_type == "opt_out":
        return bool(shipment.opted_out)
    return False


def sync_timeline_from_tms(
    db: Session,
    awb: str,
    tms_shipment: TmsShipment,
    conversation_id: str | None = None,
) -> None:
    existing = db.execute(
        select(TimelineEvent.event_type, TimelineEvent.detail, TimelineEvent.occurred_at).where(
            TimelineEvent.awb == awb,
            TimelineEvent.source == "tms",
        )
    ).all()
    seen = {(e[0], e[1], e[2].replace(tzinfo=timezone.utc) if e[2].tzinfo is None else e[2]) for e in existing}
    for entry in tms_shipment.timeline:
        dt = _parse_iso_dt(entry.at) or datetime.now(timezone.utc)
        key = (entry.event, entry.detail or "", dt)
        if key not in seen:
            db.add(
                TimelineEvent(
                    awb=awb,
                    conversation_id=conversation_id,
                    source="tms",
                    event_type=entry.event,
                    detail=entry.detail or "",
                    occurred_at=dt,
                )
            )
            seen.add(key)


def upsert_shipment_from_tms(
    db: Session,
    *,
    ndr: TmsNdrEvent | None = None,
    tms_shipment: TmsShipment | None = None,
    tms_key_hash: str | None = None,
    tms_key_enc: str | None = None,
) -> Shipment:
    awb = (ndr.awb if ndr else None) or (tms_shipment.awb if tms_shipment else "")
    if not awb:
        raise ValueError("Either ndr or tms_shipment must be provided")

    shipment = db.execute(select(Shipment).where(Shipment.awb == awb)).scalar_one_or_none()
    if shipment is None:
        shipment = Shipment(
            awb=awb,
            ndr_id=ndr.ndr_id if ndr else None,
            brand=(ndr.brand if ndr else None) or (tms_shipment.brand if tms_shipment else None) or "Unknown",
            reason_code=normalize_reason_code(ndr.reason_code if ndr else "CUSTOMER_NOT_REACHABLE"),
            courier_remark=ndr.courier_remark if ndr else None,
            attempt_no=ndr.attempt_no if ndr else 1,
            attempted_at=_parse_iso_dt(ndr.attempted_at) if ndr else None,
            payment_mode=(ndr.payment_mode if ndr else None)
            or (tms_shipment.payment_mode if tms_shipment else "COD"),
            cod_amount=(ndr.cod_amount if ndr else None)
            or (tms_shipment.cod_amount if tms_shipment and tms_shipment.cod_amount is not None else 0.0),
            items_json=[i.model_dump() for i in ndr.items] if ndr else [],
            customer_name=ndr.customer.name if ndr else None,
            customer_phone_masked=mask_phone(ndr.customer.phone) if ndr else None,
            customer_phone_hash=hash_pii(ndr.customer.phone) if ndr else None,
            preferred_language=ndr.customer.preferred_language if ndr else None,
            address_line1=(ndr.address.line1 if ndr else None)
            or (tms_shipment.address.line1 if tms_shipment else None),
            address_landmark=(ndr.address.landmark if ndr else None)
            or (tms_shipment.address.landmark if tms_shipment else None),
            address_city=(ndr.address.city if ndr else None)
            or (tms_shipment.address.city if tms_shipment else None),
            address_pincode=(ndr.address.pincode if ndr else None)
            or (tms_shipment.address.pincode if tms_shipment else None),
            tms_key_hash=tms_key_hash,
            tms_key_enc=tms_key_enc,
        )
        db.add(shipment)
        db.flush()
    else:
        if ndr:
            shipment.ndr_id = ndr.ndr_id
            shipment.brand = ndr.brand
            shipment.reason_code = normalize_reason_code(ndr.reason_code)
            shipment.courier_remark = ndr.courier_remark
            shipment.attempt_no = ndr.attempt_no
            if ndr.attempted_at:
                shipment.attempted_at = _parse_iso_dt(ndr.attempted_at)
            if ndr.customer.phone:
                shipment.customer_phone_masked = mask_phone(ndr.customer.phone)
                shipment.customer_phone_hash = hash_pii(ndr.customer.phone)
            if ndr.customer.name:
                shipment.customer_name = ndr.customer.name
            if ndr.customer.preferred_language:
                shipment.preferred_language = ndr.customer.preferred_language
            if ndr.items:
                shipment.items_json = [i.model_dump() for i in ndr.items]
        if tms_key_hash:
            shipment.tms_key_hash = tms_key_hash
        if tms_key_enc:
            shipment.tms_key_enc = tms_key_enc

    if tms_shipment is not None:
        shipment.tms_status = tms_shipment.status
        shipment.payment_mode = tms_shipment.payment_mode
        shipment.opted_out = bool(tms_shipment.opted_out) or shipment.opted_out
        if tms_shipment.payment_link:
            shipment.payment_link = tms_shipment.payment_link
        if tms_shipment.next_attempt:
            shipment.next_attempt_date = tms_shipment.next_attempt.date
            shipment.next_attempt_slot = tms_shipment.next_attempt.slot
        if tms_shipment.address:
            if tms_shipment.address.line1:
                shipment.address_line1 = tms_shipment.address.line1
            if tms_shipment.address.landmark:
                shipment.address_landmark = tms_shipment.address.landmark
            if tms_shipment.address.city:
                shipment.address_city = tms_shipment.address.city
            if tms_shipment.address.pincode:
                shipment.address_pincode = tms_shipment.address.pincode
        sync_timeline_from_tms(db, awb, tms_shipment)

    db.flush()
    return shipment


class TmsOperationExecutor:
    """
    Persistent operation ledger executor that guarantees:
    1. Every consequential write is recorded before network I/O.
    2. Every write uses a deterministic Idempotency-Key.
    3. Ambiguous failures (timeout, connection reset, 5xx) trigger GET reconciliation
       BEFORE any retry is attempted.
    4. Retries reuse the exact same Idempotency-Key.
    """

    def __init__(self, max_reconcile_attempts: int = 3) -> None:
        self.max_reconcile_attempts = max_reconcile_attempts

    async def execute(
        self,
        db: Session,
        client: TmsClientProtocol,
        *,
        awb: str,
        conversation_id: str | None,
        action_type: str,
        payload: dict[str, Any],
        correlation_id: str | None = None,
    ) -> tuple[TmsOperation, TmsShipment]:
        corr_id = correlation_id or uuid.uuid4().hex[:16]
        idem_key = compute_idempotency_key(awb, conversation_id, action_type, payload)
        endpoint_path = ENDPOINT_BY_ACTION[action_type].format(awb=awb)

        op = db.execute(
            select(TmsOperation).where(TmsOperation.idempotency_key == idem_key)
        ).scalar_one_or_none()

        if op is not None and op.status in ("succeeded", "reconciled_succeeded"):
            # Safe replay from ledger without duplicating the write
            latest = await client.get_shipment(awb, correlation_id=corr_id)
            upsert_shipment_from_tms(db, tms_shipment=latest)
            db.commit()
            return op, latest

        if op is not None and op.status in ("in_flight", "ambiguous"):
            # Reconcile prior in-flight/ambiguous attempt before issuing a retry
            reconciled = await self._reconcile(client, awb, action_type, payload, corr_id)
            if reconciled is not None:
                op.status = "reconciled_succeeded"
                op.response_json = reconciled.model_dump()
                op.completed_at = datetime.now(timezone.utc)
                upsert_shipment_from_tms(db, tms_shipment=reconciled)
                db.commit()
                logger.info(
                    "tms_operation_pre_retry_reconciled",
                    awb=awb,
                    action_type=action_type,
                    idempotency_key=idem_key,
                    correlation_id=corr_id,
                )
                return op, reconciled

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
            db.commit()

        for attempt in range(1, self.max_reconcile_attempts + 1):
            op.status = "in_flight"
            op.attempts += 1
            op.updated_at = datetime.now(timezone.utc)
            db.commit()

            try:
                result = await self._dispatch(client, awb, action_type, payload, idem_key, corr_id)
                op.status = "succeeded"
                op.last_http_status = 200
                op.response_json = result.model_dump()
                op.completed_at = datetime.now(timezone.utc)
                op.last_error_code = None
                op.last_error_message = None
                upsert_shipment_from_tms(db, tms_shipment=result)
                # Refresh full timeline if the write response omitted timeline
                if not result.timeline:
                    try:
                        full = await client.get_shipment(awb, correlation_id=corr_id)
                        sync_timeline_from_tms(db, awb, full, conversation_id=conversation_id)
                        if full.payment_link and not result.payment_link:
                            result.payment_link = full.payment_link
                    except TmsApiError:
                        pass
                db.commit()
                logger.info(
                    "tms_operation_succeeded",
                    awb=awb,
                    action_type=action_type,
                    idempotency_key=idem_key,
                    attempts=op.attempts,
                    correlation_id=corr_id,
                )
                return op, result

            except TmsApiError as exc:
                op.status = "failed"
                op.last_http_status = exc.status_code
                op.last_error_code = exc.error_code
                op.last_error_message = str(exc)
                op.updated_at = datetime.now(timezone.utc)
                db.commit()
                logger.warning(
                    "tms_operation_rejected",
                    awb=awb,
                    action_type=action_type,
                    status_code=exc.status_code,
                    error_code=exc.error_code,
                    idempotency_key=idem_key,
                    correlation_id=corr_id,
                )
                raise

            except TmsAmbiguousWriteError as exc:
                op.status = "ambiguous"
                op.last_http_status = exc.last_status_code
                op.last_error_code = "AMBIGUOUS_WRITE"
                op.last_error_message = str(exc)
                op.updated_at = datetime.now(timezone.utc)
                db.commit()

                # Reconcile BEFORE retrying!
                reconciled = await self._reconcile(client, awb, action_type, payload, corr_id)
                if reconciled is not None:
                    op.status = "reconciled_succeeded"
                    op.response_json = reconciled.model_dump()
                    op.completed_at = datetime.now(timezone.utc)
                    upsert_shipment_from_tms(db, tms_shipment=reconciled)
                    db.commit()
                    logger.info(
                        "tms_operation_reconciled_succeeded",
                        awb=awb,
                        action_type=action_type,
                        idempotency_key=idem_key,
                        attempts=op.attempts,
                        correlation_id=corr_id,
                    )
                    return op, reconciled

                op.status = "reconciled_not_applied"
                op.updated_at = datetime.now(timezone.utc)
                db.commit()
                if attempt < self.max_reconcile_attempts:
                    await asyncio.sleep(0.4 * attempt)
                    continue
                raise

        raise TmsAmbiguousWriteError(
            "Exhausted reconciliation attempts",
            idempotency_key=idem_key,
        )

    async def _dispatch(
        self,
        client: TmsClientProtocol,
        awb: str,
        action_type: str,
        payload: dict[str, Any],
        idempotency_key: str,
        correlation_id: str,
    ) -> TmsShipment:
        if action_type == "reattempt":
            return await client.schedule_reattempt(
                awb,
                date=str(payload["date"]),
                slot=str(payload["slot"]),
                note=str(payload.get("note") or "customer confirmed via NDR rescue"),
                idempotency_key=idempotency_key,
                correlation_id=correlation_id,
            )
        if action_type == "address":
            return await client.update_address(
                awb,
                line1=str(payload["line1"]),
                landmark=str(payload["landmark"]),
                city=str(payload.get("city") or ""),
                pincode=str(payload["pincode"]),
                idempotency_key=idempotency_key,
                correlation_id=correlation_id,
            )
        if action_type == "prepaid":
            return await client.switch_to_prepaid(
                awb,
                idempotency_key=idempotency_key,
                correlation_id=correlation_id,
            )
        if action_type == "rto":
            return await client.confirm_rto(
                awb,
                reason=str(payload.get("reason") or "customer_refused"),
                idempotency_key=idempotency_key,
                correlation_id=correlation_id,
            )
        if action_type == "opt_out":
            return await client.opt_out(
                awb,
                idempotency_key=idempotency_key,
                correlation_id=correlation_id,
            )
        raise ValueError(f"Unsupported TMS action: {action_type}")

    async def _reconcile(
        self,
        client: TmsClientProtocol,
        awb: str,
        action_type: str,
        payload: dict[str, Any],
        correlation_id: str,
    ) -> TmsShipment | None:
        try:
            current = await client.get_shipment(awb, correlation_id=correlation_id)
        except TmsApiError as exc:
            logger.warning(
                "tms_reconcile_get_failed",
                awb=awb,
                action_type=action_type,
                error_code=exc.error_code,
                correlation_id=correlation_id,
            )
            return None
        if _matches_expected_state(action_type, payload, current):
            return current
        return None


async def poll_open_ndrs(
    db: Session,
    client: TmsClientProtocol,
    *,
    max_pages: int = 2,
    per_page: int = 50,
    tms_key_hash: str | None = None,
    tms_key_enc: str | None = None,
) -> dict[str, Any]:
    """Paginated NDR polling loop (webhooks can drop events)."""
    cursor_row = db.execute(select(SyncCursor).where(SyncCursor.key == "ndr_open_page")).scalar_one_or_none()
    start_page = int(cursor_row.value) if cursor_row and cursor_row.value.isdigit() else 1

    ingested = 0
    pages_fetched = 0
    page = start_page
    next_page: int | None = start_page

    while pages_fetched < max_pages and next_page is not None:
        page_data = await client.get_ndr_page(status="open", page=page, per_page=per_page)
        pages_fetched += 1
        for ndr in page_data.data:
            upsert_shipment_from_tms(
                db,
                ndr=ndr,
                tms_key_hash=tms_key_hash,
                tms_key_enc=tms_key_enc,
            )
            ingested += 1
        next_page = page_data.next_page
        if next_page is None:
            new_cursor = "1"
        else:
            new_cursor = str(next_page)
            page = next_page
        if cursor_row is None:
            cursor_row = SyncCursor(key="ndr_open_page", value=new_cursor)
            db.add(cursor_row)
        else:
            cursor_row.value = new_cursor
            cursor_row.updated_at = datetime.now(timezone.utc)
        db.commit()

    return {
        "pages_fetched": pages_fetched,
        "ingested": ingested,
        "next_page": next_page,
    }

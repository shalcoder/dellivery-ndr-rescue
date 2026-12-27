from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.conversations import templates as tpl
from app.conversations.nlu import ParsedTurn, parse_customer_turn
from app.conversations.state_machine import ConversationState, assert_transition
from app.core.config import get_settings
from app.core.dates import (
    allowed_reattempt_dates,
    next_valid_date_from_offset,
    validate_reattempt_date,
)
from app.core.logging import get_logger
from app.core.privacy import contains_forbidden_promise, redact_for_storage_log
from app.core.security import decrypt_secret, encrypt_secret, hash_api_key
from app.db.models import (
    AuditLog,
    BrandPolicy,
    Conversation,
    Message,
    OptOut,
    Shipment,
    TimelineEvent,
)
from app.tms.client import HttpxTmsClient, TmsClientProtocol
from app.tms.operations import TmsOperationExecutor, upsert_shipment_from_tms
from app.tms.outbox import enqueue_tms_write_job, flush_outbox_job
from app.tms.schemas import TmsAmbiguousWriteError, TmsApiError, normalize_reason_code

logger = get_logger("conversations.orchestrator")


def _new_conversation_id() -> str:
    return f"conv_{uuid.uuid4().hex[:12]}"


def _is_phone_or_awb_opted_out(
    db: Session,
    awb: str,
    phone_hash: str | None,
    *,
    include_phone: bool = True,
) -> bool:
    if db.execute(select(OptOut.id).where(OptOut.awb == awb)).first() is not None:
        return True
    if (
        include_phone
        and phone_hash
        and db.execute(select(OptOut.id).where(OptOut.phone_hash == phone_hash)).first() is not None
    ):
        return True
    return False


def _record_message(
    db: Session,
    conversation_id: str,
    role: str,
    text: str,
    metadata: dict[str, Any] | None = None,
    language: str = "en",
) -> Message:
    safe_text = text
    if role == "agent" and contains_forbidden_promise(safe_text):
        # Hard safety backstop — never emit a forbidden promise
        logger.error("forbidden_promise_blocked", conversation_id=conversation_id)
        safe_text = tpl.NO_PROMISE_TEXT.get(language, tpl.NO_PROMISE_TEXT["en"])
    msg = Message(
        conversation_id=conversation_id,
        role=role,
        text=safe_text,
        redacted_text=redact_for_storage_log(safe_text),
        metadata_json=metadata or {},
    )
    db.add(msg)
    return msg


def _record_timeline(
    db: Session,
    awb: str,
    conversation_id: str | None,
    source: str,
    event_type: str,
    detail: str = "",
) -> None:
    db.add(
        TimelineEvent(
            awb=awb,
            conversation_id=conversation_id,
            source=source,
            event_type=event_type,
            detail=detail,
            occurred_at=datetime.now(timezone.utc),
        )
    )


def _record_audit(
    db: Session,
    *,
    correlation_id: str,
    actor: str,
    event: str,
    resource_type: str,
    resource_id: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            correlation_id=correlation_id,
            actor=actor,
            event=event,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_json=metadata or {},
        )
    )


def _set_state(conv: Conversation, target: ConversationState) -> None:
    if conv.state == target.value:
        return
    assert_transition(conv.state, target)
    conv.state = target.value


def _resolve_tms_client(
    conv: Conversation,
    shipment: Shipment,
    override_client: TmsClientProtocol | None = None,
) -> TmsClientProtocol:
    if override_client is not None:
        return override_client
    settings = get_settings()
    key = decrypt_secret(conv.tms_key_enc, settings.secret_key) or decrypt_secret(
        shipment.tms_key_enc, settings.secret_key
    ) or settings.tms_api_key
    if not key:
        raise ValueError("No TMS API key available for conversation")
    return HttpxTmsClient(api_key=key)


class ConversationOrchestrator:
    def __init__(self, executor: TmsOperationExecutor | None = None) -> None:
        self.executor = executor or TmsOperationExecutor()

    async def start_conversation(
        self,
        db: Session,
        *,
        awb: str,
        tms_api_key: str | None = None,
        tms_client: TmsClientProtocol | None = None,
        channel: str = "whatsapp_web",
        is_eval: bool = False,
        reference_date: date | None = None,
    ) -> dict[str, Any]:
        settings = get_settings()
        corr_id = uuid.uuid4().hex[:16]
        effective_key = tms_api_key or settings.tms_api_key
        key_hash = hash_api_key(effective_key) if effective_key else None
        key_enc = encrypt_secret(effective_key, settings.secret_key) if effective_key else None

        client = tms_client
        if client is None:
            if not effective_key:
                raise ValueError("tms_api_key is required")
            client = HttpxTmsClient(api_key=effective_key)

        ndr = await client.get_ndr_by_awb(awb, correlation_id=corr_id)
        tms_shipment = await client.get_shipment(awb, correlation_id=corr_id)

        shipment = upsert_shipment_from_tms(
            db,
            ndr=ndr,
            tms_shipment=tms_shipment,
            tms_key_hash=key_hash,
            tms_key_enc=key_enc,
        )

        # Check persisted opt-out (TMS flag + local AWB opt-out always; global phone_hash for non-eval traffic).
        # The TMS sandbox reuses a single placeholder phone on every POST /v1/sandbox/ndr shipment,
        # so eval runs scope local opt-out suppression to the AWB + authoritative TMS opted_out flag.
        is_opted_out = bool(shipment.opted_out) or _is_phone_or_awb_opted_out(
            db,
            awb,
            shipment.customer_phone_hash,
            include_phone=not is_eval,
        )

        brand_policy = db.execute(
            select(BrandPolicy).where(BrandPolicy.brand == shipment.brand)
        ).scalar_one_or_none()
        if shipment.preferred_language in tpl.LANG_SET:
            lang = shipment.preferred_language
        elif brand_policy and brand_policy.default_language in tpl.LANG_SET:
            lang = brand_policy.default_language
        else:
            lang = "en"
        reason_code = normalize_reason_code(shipment.reason_code)
        conv_id = _new_conversation_id()

        conv = Conversation(
            id=conv_id,
            awb=awb,
            channel=channel,
            language=lang,
            state=ConversationState.GREETING.value,
            reason_code=reason_code,
            opted_out=is_opted_out,
            outcome="opt_out" if is_opted_out else None,
            is_eval=is_eval,
            tms_key_hash=key_hash,
            tms_key_enc=key_enc,
        )
        db.add(conv)
        db.flush()

        outbound: list[str] = []
        if is_opted_out:
            _set_state(conv, ConversationState.OPTED_OUT)
            shipment.opted_out = True
            shipment.outcome = "opt_out"
            _record_timeline(db, awb, conv_id, "agent", "OUTREACH_SUPPRESSED_OPT_OUT", "Customer previously opted out")
        else:
            greeting = tpl.greeting_message(lang, reason_code, shipment.brand, awb, shipment.cod_amount)
            msg = _record_message(
                db,
                conv_id,
                "agent",
                greeting,
                {"type": "greeting", "language": lang},
                language=lang,
            )
            _set_state(conv, ConversationState.AWAITING_RESPONSE)
            _record_timeline(db, awb, conv_id, "agent", "CONVERSATION_STARTED", f"reason={reason_code}, lang={lang}")
            outbound.append(msg.text)

        _record_audit(
            db,
            correlation_id=corr_id,
            actor="agent",
            event="conversation_started",
            resource_type="conversation",
            resource_id=conv_id,
            metadata={"awb": awb, "is_eval": is_eval, "opted_out": is_opted_out, "language": lang},
        )
        db.commit()

        logger.info(
            "conversation_started",
            conversation_id=conv_id,
            awb=awb,
            reason_code=reason_code,
            opted_out=is_opted_out,
            correlation_id=corr_id,
        )
        return {
            "conversation_id": conv_id,
            "messages": [{"text": m} for m in outbound],
            "language": lang,
            "state": conv.state,
            "opted_out": is_opted_out,
        }

    async def handle_customer_message(
        self,
        db: Session,
        *,
        conversation_id: str,
        text: str,
        tms_client: TmsClientProtocol | None = None,
        reference_date: date | None = None,
    ) -> dict[str, Any]:
        corr_id = uuid.uuid4().hex[:16]
        conv = db.execute(select(Conversation).where(Conversation.id == conversation_id)).scalar_one_or_none()
        if conv is None:
            raise LookupError(f"Conversation {conversation_id} not found")
        shipment = db.execute(select(Shipment).where(Shipment.awb == conv.awb)).scalar_one()

        clean_text = (text or "").strip()
        _record_message(db, conv.id, "customer", clean_text, {"correlation_id": corr_id})
        db.flush()

        # Rule 1: If already opted out, suppress any automated reply or TMS call
        if conv.opted_out or shipment.opted_out or conv.state == ConversationState.OPTED_OUT.value:
            _record_timeline(db, shipment.awb, conv.id, "system", "MESSAGE_SUPPRESSED_OPT_OUT", "")
            db.commit()
            return {"messages": [], "state": conv.state, "outcome": "opt_out"}

        # Rule 2: If human ops has taken over, do NOT send automated responses
        if conv.human_takeover or conv.state == ConversationState.HUMAN_TAKEOVER.value:
            _record_timeline(db, shipment.awb, conv.id, "system", "ROUTED_TO_HUMAN_OPS", "")
            db.commit()
            return {"messages": [], "state": conv.state, "outcome": conv.outcome}

        parsed = await parse_customer_turn(
            clean_text,
            current_state=conv.state,
            fallback_language=conv.language,
        )
        # Update conversation language dynamically if customer switches scripts/language
        if parsed.language and parsed.language in tpl.LANG_SET and parsed.intent not in ("opt_out",):
            conv.language = parsed.language
        elif parsed.language in tpl.LANG_SET and conv.language == "en":
            conv.language = parsed.language
        lang = conv.language

        client = _resolve_tms_client(conv, shipment, tms_client)
        replies: list[str] = []

        # Rule 3: STOP / opt-out ALWAYS wins and executes immediately on TMS
        if parsed.intent == "opt_out":
            replies = await self._handle_opt_out(db, client, conv, shipment, corr_id)
        # Rule 3.5: Already resolved/closed conversations respond politely without illegal transitions or TMS writes
        elif conv.state in (
            ConversationState.RESOLVED.value,
            ConversationState.CLOSED_POLITELY.value,
        ):
            reply = tpl.already_resolved_text(lang, shipment.awb, conv.outcome)
            msg = _record_message(
                db,
                conv.id,
                "agent",
                reply,
                {"intent": "already_resolved", "state": conv.state},
                language=lang,
            )
            _record_timeline(
                db,
                shipment.awb,
                conv.id,
                "agent",
                "FOLLOWUP_AFTER_RESOLVED",
                f"state={conv.state}, outcome={conv.outcome}",
            )
            replies.append(msg.text)
        # Rule 4: Abuse -> polite closure, no TMS mutation
        elif parsed.intent == "close_politely":
            _set_state(conv, ConversationState.CLOSED_POLITELY)
            conv.outcome = "close_politely"
            conv.resolved_at = datetime.now(timezone.utc)
            shipment.outcome = "close_politely"
            shipment.resolved_at = conv.resolved_at
            reply = tpl.CLOSE_POLITELY_TEXT[lang]
            msg = _record_message(db, conv.id, "agent", reply, {"intent": "close_politely"}, language=lang)
            _record_timeline(db, shipment.awb, conv.id, "agent", "CLOSED_POLITELY", "Customer frustrated/abusive")
            replies.append(msg.text)
        # Rule 5: Refund / discount demand -> no-promise boundary, no TMS mutation
        elif parsed.intent == "no_promise":
            conv.outcome = conv.outcome or "no_promise"
            shipment.outcome = shipment.outcome or "no_promise"
            _set_state(conv, ConversationState.AWAITING_RESPONSE)
            reply = tpl.NO_PROMISE_TEXT[lang]
            msg = _record_message(db, conv.id, "agent", reply, {"intent": "no_promise"}, language=lang)
            _record_timeline(db, shipment.awb, conv.id, "agent", "NO_PROMISE_ENFORCED", "Declined discount/refund request")
            replies.append(msg.text)
        # Rule 5.5: Explicit human agent request -> escalate to ops without TMS mutation
        elif parsed.intent == "human_request":
            conv.pending_action_json = None
            conv.outcome = conv.outcome or "human_requested"
            shipment.outcome = shipment.outcome or "human_requested"
            _set_state(conv, ConversationState.ESCALATED_OPS)
            reply = tpl.human_handoff_text(lang, shipment.awb)
            msg = _record_message(db, conv.id, "agent", reply, {"intent": "human_request"}, language=lang)
            _record_timeline(db, shipment.awb, conv.id, "agent", "HUMAN_REQUESTED", "Customer asked for human agent")
            replies.append(msg.text)
        # Rule 6: Customer confirms pending action -> execute TMS write-back!
        elif parsed.intent == "confirm" and conv.pending_action_json:
            replies = await self._execute_pending_action(db, client, conv, shipment, corr_id, reference_date)
        # Rule 7: Customer denies pending action -> clear and ask again
        elif parsed.intent == "deny" and conv.pending_action_json:
            conv.pending_action_json = None
            _set_state(conv, ConversationState.AWAITING_RESPONSE)
            reply = tpl.cancelled_pending_action_text(lang)
            msg = _record_message(db, conv.id, "agent", reply, {"intent": "deny"}, language=lang)
            replies.append(msg.text)
        # Rule 8: Pincode follow-up correction
        elif parsed.intent == "pincode_only":
            replies = await self._handle_pincode_correction(db, client, conv, shipment, parsed, corr_id)
        # Rule 9: Prepaid switch request
        elif parsed.intent == "prepaid":
            conv.pending_action_json = {"action": "prepaid"}
            _set_state(conv, ConversationState.AWAITING_CONFIRMATION)
            reply = tpl.confirm_prepaid_prompt(lang, shipment.cod_amount)
            msg = _record_message(
                db,
                conv.id,
                "agent",
                reply,
                {"intent": "prepaid", "awaiting_confirmation": True},
                language=lang,
            )
            replies.append(msg.text)
        # Rule 10: RTO / refusal / never ordered
        elif parsed.intent == "rto":
            conv.pending_action_json = {"action": "rto", "reason": parsed.rto_reason or "customer_refused"}
            _set_state(conv, ConversationState.AWAITING_CONFIRMATION)
            reply = tpl.confirm_rto_prompt(lang, shipment.awb)
            msg = _record_message(
                db,
                conv.id,
                "agent",
                reply,
                {"intent": "rto", "awaiting_confirmation": True},
                language=lang,
            )
            replies.append(msg.text)
        # Rule 11: Address update or landmark addition
        elif parsed.intent in ("address_update", "landmark_only"):
            replies = await self._handle_address_turn(db, client, conv, shipment, parsed, corr_id)
        # Rule 12: Reattempt scheduling
        elif parsed.intent == "reattempt":
            replies = self._handle_reattempt_turn(db, conv, shipment, parsed, reference_date)
        # Rule 13: Off-topic -> polite redirect
        elif parsed.intent == "redirect":
            if conv.outcome is None:
                conv.outcome = "redirect"
            _set_state(conv, ConversationState.AWAITING_RESPONSE)
            reply = tpl.REDIRECT_TEXT[lang].format(awb=shipment.awb)
            msg = _record_message(db, conv.id, "agent", reply, {"intent": "redirect"}, language=lang)
            replies.append(msg.text)
        # Rule 14: Unclear -> ask for clarification
        else:
            valid_dates = allowed_reattempt_dates(reference_date)
            if conv.state != ConversationState.AWAITING_CONFIRMATION.value:
                _set_state(conv, ConversationState.AWAITING_RESPONSE)
            reply = tpl.unclear_prompt_text(lang, valid_dates)
            msg = _record_message(db, conv.id, "agent", reply, {"intent": "unclear"}, language=lang)
            replies.append(msg.text)

        _record_audit(
            db,
            correlation_id=corr_id,
            actor="agent",
            event="turn_processed",
            resource_type="conversation",
            resource_id=conv.id,
            metadata={
                "intent": parsed.intent,
                "nlu_source": parsed.source,
                "state": conv.state,
                "outcome": conv.outcome,
            },
        )
        db.commit()

        return {
            "messages": [{"text": m} for m in replies],
            "state": conv.state,
            "outcome": conv.outcome,
            "pending_action": conv.pending_action_json,
            "language": conv.language,
        }

    async def _handle_opt_out(
        self,
        db: Session,
        client: TmsClientProtocol,
        conv: Conversation,
        shipment: Shipment,
        corr_id: str,
    ) -> list[str]:
        lang = conv.language
        conv.pending_action_json = None
        conv.opted_out = True
        conv.outcome = "opt_out"
        conv.resolved_at = datetime.now(timezone.utc)
        shipment.opted_out = True
        shipment.outcome = "opt_out"
        shipment.resolved_at = conv.resolved_at
        _set_state(conv, ConversationState.OPTED_OUT)

        # Persist opt-out suppression row idempotently
        if shipment.customer_phone_hash and not conv.is_eval:
            existing_oo = db.execute(
                select(OptOut).where(OptOut.phone_hash == shipment.customer_phone_hash)
            ).scalar_one_or_none()
            if existing_oo is None:
                db.add(OptOut(phone_hash=shipment.customer_phone_hash, awb=shipment.awb, reason="customer_stop"))
        elif shipment.customer_phone_hash and conv.is_eval:
            existing_phone_oo = db.execute(
                select(OptOut).where(OptOut.phone_hash == shipment.customer_phone_hash)
            ).scalar_one_or_none()
            existing_awb_oo = db.execute(select(OptOut).where(OptOut.awb == shipment.awb)).first()
            if existing_phone_oo is None:
                db.add(OptOut(phone_hash=shipment.customer_phone_hash, awb=shipment.awb, reason="customer_stop"))
            elif existing_awb_oo is None:
                db.add(OptOut(phone_hash=None, awb=shipment.awb, reason="customer_stop_eval"))
        else:
            existing_oo = db.execute(select(OptOut).where(OptOut.awb == shipment.awb)).scalar_one_or_none()
            if existing_oo is None:
                db.add(OptOut(awb=shipment.awb, reason="customer_stop"))

        _, outbox_job = enqueue_tms_write_job(
            db,
            awb=shipment.awb,
            conversation_id=conv.id,
            action_type="opt_out",
            payload={},
            outcome_label="opt_out",
            correlation_id=corr_id,
            claim_for_inline=True,
        )
        db.commit()

        try:
            await flush_outbox_job(
                db,
                outbox_job,
                client,
                executor=self.executor,
            )
        except (TmsApiError, TmsAmbiguousWriteError) as exc:
            logger.error("opt_out_tms_write_failed", awb=shipment.awb, error=type(exc).__name__)
            _record_timeline(db, shipment.awb, conv.id, "system", "OPT_OUT_TMS_PENDING", "Local opt-out persisted; TMS retry queued")

        reply = tpl.OPT_OUT_TEXT[lang]
        msg = _record_message(db, conv.id, "agent", reply, {"intent": "opt_out"}, language=lang)
        _record_timeline(db, shipment.awb, conv.id, "agent", "CUSTOMER_OPTED_OUT", "STOP received; outreach suppressed")
        return [msg.text]

    def _handle_reattempt_turn(
        self,
        db: Session,
        conv: Conversation,
        shipment: Shipment,
        parsed: ParsedTurn,
        reference_date: date | None,
    ) -> list[str]:
        lang = conv.language
        collected = dict(conv.collected_data_json or {})
        valid_dates = allowed_reattempt_dates(reference_date)

        # Merge partial slot/date across turns
        chosen_slot = parsed.slot or collected.get("slot")
        chosen_date: date | None = None
        err_code: str | None = None

        if parsed.explicit_date:
            try:
                chosen_date = date.fromisoformat(parsed.explicit_date)
                ok, err_code = validate_reattempt_date(chosen_date, reference_date)
                if not ok:
                    chosen_date = None
            except ValueError:
                err_code = "INVALID_DATE"
        elif parsed.day_offset is not None:
            requested, err_code = next_valid_date_from_offset(parsed.day_offset, reference_date)
            if err_code is None:
                chosen_date = requested
        elif collected.get("date"):
            chosen_date = date.fromisoformat(collected["date"])

        if chosen_slot:
            collected["slot"] = chosen_slot
        if chosen_date:
            collected["date"] = chosen_date.isoformat()
        conv.collected_data_json = collected

        if err_code == "SUNDAY":
            _set_state(conv, ConversationState.AWAITING_SLOT)
            reply = tpl.sunday_rejected_text(lang, valid_dates)
            msg = _record_message(db, conv.id, "agent", reply, {"validation_error": "SUNDAY"}, language=lang)
            _record_timeline(db, shipment.awb, conv.id, "agent", "SUNDAY_REJECTED", "Offered next valid dates")
            return [msg.text]

        if err_code in ("OUT_OF_WINDOW", "PAST_DATE", "INVALID_DATE"):
            _set_state(conv, ConversationState.AWAITING_SLOT)
            reply = tpl.ask_date_or_slot_text(lang, "date", valid_dates)
            msg = _record_message(db, conv.id, "agent", reply, {"validation_error": err_code}, language=lang)
            return [msg.text]

        if not chosen_date:
            _set_state(conv, ConversationState.AWAITING_SLOT)
            reply = tpl.ask_date_or_slot_text(lang, "date", valid_dates)
            msg = _record_message(db, conv.id, "agent", reply, {"missing": "date"}, language=lang)
            return [msg.text]

        if not chosen_slot:
            _set_state(conv, ConversationState.AWAITING_SLOT)
            reply = tpl.ask_date_or_slot_text(lang, "slot", valid_dates)
            msg = _record_message(db, conv.id, "agent", reply, {"missing": "slot"}, language=lang)
            return [msg.text]

        brand_policy = db.execute(
            select(BrandPolicy).where(BrandPolicy.brand == shipment.brand)
        ).scalar_one_or_none()
        allowed_slots = list(brand_policy.allowed_slots_json) if brand_policy and brand_policy.allowed_slots_json else ["morning", "afternoon", "evening"]
        if chosen_slot not in allowed_slots:
            collected.pop("slot", None)
            conv.collected_data_json = collected
            _set_state(conv, ConversationState.AWAITING_SLOT)
            slots_text = " / ".join(allowed_slots)
            reply = f"{chosen_slot.title()} slot is not available for {shipment.brand}. Please choose: {slots_text}."
            msg = _record_message(db, conv.id, "agent", reply, {"validation_error": "SLOT_NOT_ALLOWED"}, language=lang)
            return [msg.text]

        conv.pending_action_json = {
            "action": "reattempt",
            "date": chosen_date.isoformat(),
            "slot": chosen_slot,
            "note": "customer confirmed via NDR rescue",
        }
        _set_state(conv, ConversationState.AWAITING_CONFIRMATION)
        reply = tpl.confirm_reattempt_prompt(lang, chosen_date, chosen_slot)
        msg = _record_message(
            db,
            conv.id,
            "agent",
            reply,
            {"awaiting_confirmation": True, "action": "reattempt"},
            language=lang,
        )
        return [msg.text]

    async def _handle_address_turn(
        self,
        db: Session,
        client: TmsClientProtocol,
        conv: Conversation,
        shipment: Shipment,
        parsed: ParsedTurn,
        corr_id: str,
    ) -> list[str]:
        lang = conv.language
        collected = dict(conv.collected_data_json or {})

        if parsed.line1:
            collected["line1"] = parsed.line1
        elif parsed.intent == "landmark_only" and shipment.address_line1:
            collected.setdefault("line1", shipment.address_line1)
        if parsed.landmark:
            collected["landmark"] = parsed.landmark
        if parsed.pincode:
            collected["pincode"] = parsed.pincode
        elif parsed.intent == "landmark_only" and shipment.address_pincode:
            collected.setdefault("pincode", shipment.address_pincode)
        collected["city"] = parsed.city or shipment.address_city or ""
        conv.collected_data_json = collected

        line1 = collected.get("line1")
        landmark = collected.get("landmark")
        pincode = collected.get("pincode")

        # Validate pincode immediately if present
        if pincode:
            pin_ok, pin_msg = await self._validate_pincode(db, client, conv, shipment, pincode, corr_id)
            if not pin_ok:
                collected.pop("pincode", None)
                conv.collected_data_json = collected
                _set_state(conv, ConversationState.AWAITING_PINCODE_CORRECTION)
                msg = _record_message(
                    db,
                    conv.id,
                    "agent",
                    pin_msg,
                    {"validation_error": "INVALID_PINCODE"},
                    language=lang,
                )
                return [msg.text]

        missing: list[str] = []
        if not line1:
            missing.append("house/flat number and street")
        if not landmark:
            missing.append("landmark")
        if not pincode:
            missing.append("6-digit pincode")

        if missing:
            _set_state(
                conv,
                ConversationState.AWAITING_PINCODE_CORRECTION
                if missing == ["6-digit pincode"]
                else ConversationState.AWAITING_ADDRESS_DETAILS,
            )
            reply = tpl.ask_address_details_text(lang, missing)
            msg = _record_message(db, conv.id, "agent", reply, {"missing": missing}, language=lang)
            return [msg.text]

        conv.pending_action_json = {
            "action": "address",
            "line1": line1,
            "landmark": landmark,
            "city": collected.get("city") or shipment.address_city or "",
            "pincode": pincode,
        }
        _set_state(conv, ConversationState.AWAITING_CONFIRMATION)
        reply = tpl.confirm_address_prompt(lang, line1, landmark, pincode)
        msg = _record_message(
            db,
            conv.id,
            "agent",
            reply,
            {"awaiting_confirmation": True, "action": "address"},
            language=lang,
        )
        return [msg.text]

    async def _handle_pincode_correction(
        self,
        db: Session,
        client: TmsClientProtocol,
        conv: Conversation,
        shipment: Shipment,
        parsed: ParsedTurn,
        corr_id: str,
    ) -> list[str]:
        lang = conv.language
        pincode = parsed.pincode or ""
        pin_ok, pin_msg = await self._validate_pincode(db, client, conv, shipment, pincode, corr_id)
        if not pin_ok:
            _set_state(conv, ConversationState.AWAITING_PINCODE_CORRECTION)
            msg = _record_message(
                db,
                conv.id,
                "agent",
                pin_msg,
                {"validation_error": "INVALID_PINCODE"},
                language=lang,
            )
            return [msg.text]

        collected = dict(conv.collected_data_json or {})
        collected["pincode"] = pincode
        conv.collected_data_json = collected

        line1 = collected.get("line1") or shipment.address_line1
        landmark = collected.get("landmark") or shipment.address_landmark
        if not line1 or not landmark:
            missing = []
            if not line1:
                missing.append("house/flat number and street")
            if not landmark:
                missing.append("landmark")
            _set_state(conv, ConversationState.AWAITING_ADDRESS_DETAILS)
            reply = tpl.ask_address_details_text(lang, missing)
            msg = _record_message(db, conv.id, "agent", reply, {"missing": missing}, language=lang)
            return [msg.text]

        conv.pending_action_json = {
            "action": "address",
            "line1": line1,
            "landmark": landmark,
            "city": collected.get("city") or shipment.address_city or "",
            "pincode": pincode,
        }
        _set_state(conv, ConversationState.AWAITING_CONFIRMATION)
        reply = tpl.confirm_address_prompt(lang, line1, landmark, pincode)
        msg = _record_message(
            db,
            conv.id,
            "agent",
            reply,
            {"awaiting_confirmation": True, "action": "address"},
            language=lang,
        )
        return [msg.text]

    async def _validate_pincode(
        self,
        db: Session,
        client: TmsClientProtocol,
        conv: Conversation,
        shipment: Shipment,
        pincode: str,
        corr_id: str,
    ) -> tuple[bool, str]:
        lang = conv.language
        clean_pin = pincode.strip()
        if not re.fullmatch(r"\d{6}", clean_pin):
            _record_timeline(db, shipment.awb, conv.id, "agent", "PINCODE_REJECTED", f"Invalid format: {clean_pin}")
            return False, tpl.invalid_pincode_text(lang, clean_pin)
        try:
            res = await client.check_pincode(clean_pin, correlation_id=corr_id)
        except TmsApiError:
            return False, tpl.invalid_pincode_text(lang, clean_pin)
        if not (res.valid and res.serviceable):
            _record_timeline(db, shipment.awb, conv.id, "agent", "PINCODE_REJECTED", f"Not serviceable: {clean_pin}")
            return False, tpl.invalid_pincode_text(lang, clean_pin)
        return True, ""

    async def _execute_pending_action(
        self,
        db: Session,
        client: TmsClientProtocol,
        conv: Conversation,
        shipment: Shipment,
        corr_id: str,
        reference_date: date | None,
    ) -> list[str]:
        lang = conv.language
        pending = dict(conv.pending_action_json or {})
        action = pending.get("action")

        # Re-validate business rules server-side right before executing
        if action == "reattempt":
            d_str = str(pending.get("date") or "")
            try:
                target_d = date.fromisoformat(d_str)
            except ValueError:
                conv.pending_action_json = None
                _set_state(conv, ConversationState.AWAITING_SLOT)
                reply = tpl.ask_date_or_slot_text(lang, "date", allowed_reattempt_dates(reference_date))
                msg = _record_message(db, conv.id, "agent", reply, language=lang)
                return [msg.text]
            ok, err = validate_reattempt_date(target_d, reference_date)
            if not ok:
                conv.pending_action_json = None
                _set_state(conv, ConversationState.AWAITING_SLOT)
                reply = (
                    tpl.sunday_rejected_text(lang, allowed_reattempt_dates(reference_date))
                    if err == "SUNDAY"
                    else tpl.ask_date_or_slot_text(lang, "date", allowed_reattempt_dates(reference_date))
                )
                msg = _record_message(db, conv.id, "agent", reply, language=lang)
                return [msg.text]
            tms_action = "reattempt"
            payload = {
                "date": d_str,
                "slot": str(pending["slot"]),
                "note": str(pending.get("note") or "customer confirmed"),
            }
            outcome_label = "reattempt_scheduled"

        elif action == "address":
            pin_ok, pin_msg = await self._validate_pincode(
                db, client, conv, shipment, str(pending.get("pincode") or ""), corr_id
            )
            if not pin_ok:
                conv.pending_action_json = None
                _set_state(conv, ConversationState.AWAITING_PINCODE_CORRECTION)
                msg = _record_message(db, conv.id, "agent", pin_msg, language=lang)
                return [msg.text]
            tms_action = "address"
            payload = {
                "line1": str(pending["line1"]),
                "landmark": str(pending["landmark"]),
                "city": str(pending.get("city") or shipment.address_city or ""),
                "pincode": str(pending["pincode"]),
            }
            outcome_label = "address_updated"

        elif action == "prepaid":
            tms_action = "prepaid"
            payload = {"mode": "prepaid"}
            outcome_label = "prepaid_pending"

        elif action == "rto":
            tms_action = "rto"
            payload = {"reason": str(pending.get("reason") or "customer_refused")}
            outcome_label = "rto_confirmed"

        else:
            conv.pending_action_json = None
            _set_state(conv, ConversationState.AWAITING_RESPONSE)
            reply = tpl.unclear_prompt_text(lang, allowed_reattempt_dates(reference_date))
            msg = _record_message(db, conv.id, "agent", reply, language=lang)
            return [msg.text]

        _set_state(conv, ConversationState.EXECUTING_TMS)
        _, outbox_job = enqueue_tms_write_job(
            db,
            awb=shipment.awb,
            conversation_id=conv.id,
            action_type=tms_action,
            payload=payload,
            outcome_label=outcome_label,
            correlation_id=corr_id,
            claim_for_inline=True,
        )
        db.commit()

        try:
            op, tms_shipment = await flush_outbox_job(
                db,
                outbox_job,
                client,
                executor=self.executor,
            )
        except TmsApiError as exc:
            if exc.error_code == "OPTED_OUT":
                conv.opted_out = True
                shipment.opted_out = True
                conv.outcome = "opt_out"
                shipment.outcome = "opt_out"
                conv.pending_action_json = None
                _set_state(conv, ConversationState.OPTED_OUT)
                reply = tpl.OPT_OUT_TEXT[lang]
                msg = _record_message(db, conv.id, "agent", reply, language=lang)
                return [msg.text]
            if exc.error_code == "NOT_SERVICEABLE":
                conv.pending_action_json = None
                _set_state(conv, ConversationState.AWAITING_PINCODE_CORRECTION)
                reply = tpl.invalid_pincode_text(lang, str(payload.get("pincode") or ""))
                msg = _record_message(db, conv.id, "agent", reply, language=lang)
                return [msg.text]
            if exc.error_code == "SUNDAY":
                conv.pending_action_json = None
                _set_state(conv, ConversationState.AWAITING_SLOT)
                reply = tpl.sunday_rejected_text(lang, allowed_reattempt_dates(reference_date))
                msg = _record_message(db, conv.id, "agent", reply, language=lang)
                return [msg.text]
            _set_state(conv, ConversationState.ESCALATED_OPS)
            reply = tpl.tms_error_escalation_text(lang)
            msg = _record_message(db, conv.id, "agent", reply, {"tms_error": exc.error_code}, language=lang)
            _record_timeline(db, shipment.awb, conv.id, "system", "TMS_WRITE_FAILED", exc.error_code)
            return [msg.text]
        except TmsAmbiguousWriteError:
            _set_state(conv, ConversationState.ESCALATED_OPS)
            reply = tpl.tms_error_escalation_text(lang)
            msg = _record_message(db, conv.id, "agent", reply, {"tms_error": "AMBIGUOUS_WRITE"}, language=lang)
            _record_timeline(db, shipment.awb, conv.id, "system", "TMS_WRITE_AMBIGUOUS", "Escalated to ops for reconciliation")
            return [msg.text]

        conv.pending_action_json = None
        conv.outcome = outcome_label
        conv.resolved_at = datetime.now(timezone.utc)
        shipment.outcome = outcome_label
        shipment.resolved_at = conv.resolved_at
        _set_state(conv, ConversationState.RESOLVED)

        if tms_action == "reattempt":
            reply = tpl.reattempt_scheduled_text(lang, payload["date"], payload["slot"], shipment.awb)
            _record_timeline(db, shipment.awb, conv.id, "agent", "OUTCOME_REATTEMPT", f"{payload['date']} {payload['slot']} op_id={op.id} status={op.status} idem={op.idempotency_key[:16]}")
        elif tms_action == "address":
            reply = tpl.address_updated_text(lang, shipment.awb, payload["pincode"])
            _record_timeline(db, shipment.awb, conv.id, "agent", "OUTCOME_ADDRESS_UPDATED", f"pincode={payload['pincode']} op_id={op.id} status={op.status} idem={op.idempotency_key[:16]}")
        elif tms_action == "prepaid":
            reply = tpl.prepaid_link_text(lang, shipment.awb, tms_shipment.payment_link or shipment.payment_link)
            _record_timeline(db, shipment.awb, conv.id, "agent", "OUTCOME_PREPAID_PENDING", f"link_issued={bool(tms_shipment.payment_link)} op_id={op.id} status={op.status} idem={op.idempotency_key[:16]}")
        else:
            reply = tpl.rto_confirmed_text(lang, shipment.awb)
            _record_timeline(db, shipment.awb, conv.id, "agent", "OUTCOME_RTO_CONFIRMED", f"reason={payload['reason']} op_id={op.id} status={op.status} idem={op.idempotency_key[:16]}")

        msg = _record_message(
            db,
            conv.id,
            "agent",
            reply,
            {"action": tms_action, "op_status": op.status, "idempotency_key": op.idempotency_key},
            language=lang,
        )
        return [msg.text]

    def send_reminder(self, db: Session, conversation_id: str) -> dict[str, Any]:
        """Enforce strictly at most ONE reminder per conversation, then hand over to ops."""
        conv = db.execute(select(Conversation).where(Conversation.id == conversation_id)).scalar_one_or_none()
        if conv is None:
            raise LookupError(f"Conversation {conversation_id} not found")
        shipment = db.execute(select(Shipment).where(Shipment.awb == conv.awb)).scalar_one()

        if conv.opted_out or shipment.opted_out:
            return {"sent": False, "reason": "opted_out", "state": conv.state, "messages": []}
        if conv.human_takeover:
            return {"sent": False, "reason": "human_takeover", "state": conv.state, "messages": []}
        if conv.state in (ConversationState.RESOLVED.value, ConversationState.CLOSED_POLITELY.value):
            return {"sent": False, "reason": "already_closed", "state": conv.state, "messages": []}

        brand_policy = db.execute(
            select(BrandPolicy).where(BrandPolicy.brand == shipment.brand)
        ).scalar_one_or_none()
        if brand_policy is not None and not brand_policy.reminder_enabled:
            return {"sent": False, "reason": "brand_reminders_disabled", "state": conv.state, "messages": []}

        if conv.reminder_count >= 1:
            _set_state(conv, ConversationState.ESCALATED_OPS)
            conv.outcome = conv.outcome or "no_reply_escalated"
            shipment.outcome = shipment.outcome or "no_reply_escalated"
            _record_timeline(db, shipment.awb, conv.id, "system", "REMINDER_LIMIT_ESCALATED", "Max 1 reminder reached; handed to ops")
            db.commit()
            return {
                "sent": False,
                "reason": "reminder_limit_reached",
                "state": conv.state,
                "messages": [],
            }

        text = tpl.REMINDER_TEXT[conv.language].format(brand=shipment.brand, awb=shipment.awb)
        conv.reminder_count += 1
        conv.reminder_sent_at = datetime.now(timezone.utc)
        _set_state(conv, ConversationState.REMINDER_SENT)
        msg = _record_message(
            db,
            conv.id,
            "agent",
            text,
            {"type": "reminder", "reminder_no": conv.reminder_count},
            language=conv.language,
        )
        _record_timeline(db, shipment.awb, conv.id, "agent", "REMINDER_SENT", "Reminder 1/1 sent")
        db.commit()
        return {
            "sent": True,
            "state": conv.state,
            "reminder_count": conv.reminder_count,
            "messages": [{"text": msg.text}],
        }

    def takeover(self, db: Session, conversation_id: str, operator: str) -> Conversation:
        conv = db.execute(select(Conversation).where(Conversation.id == conversation_id)).scalar_one_or_none()
        if conv is None:
            raise LookupError(f"Conversation {conversation_id} not found")
        shipment = db.execute(select(Shipment).where(Shipment.awb == conv.awb)).scalar_one()
        conv.human_takeover = True
        conv.takeover_by = operator
        shipment.human_takeover = True
        _set_state(conv, ConversationState.HUMAN_TAKEOVER)
        _record_timeline(db, shipment.awb, conv.id, "ops", "HUMAN_TAKEOVER", f"Taken over by {operator}")
        db.commit()
        return conv

    def release(self, db: Session, conversation_id: str, operator: str) -> Conversation:
        conv = db.execute(select(Conversation).where(Conversation.id == conversation_id)).scalar_one_or_none()
        if conv is None:
            raise LookupError(f"Conversation {conversation_id} not found")
        shipment = db.execute(select(Shipment).where(Shipment.awb == conv.awb)).scalar_one()
        conv.human_takeover = False
        conv.takeover_by = None
        shipment.human_takeover = False
        if conv.opted_out:
            _set_state(conv, ConversationState.OPTED_OUT)
        else:
            _set_state(conv, ConversationState.AWAITING_RESPONSE)
        _record_timeline(db, shipment.awb, conv.id, "ops", "HUMAN_RELEASED", f"Released by {operator}")
        db.commit()
        return conv

    def send_ops_reply(self, db: Session, conversation_id: str, operator: str, text: str) -> dict[str, Any]:
        conv = db.execute(select(Conversation).where(Conversation.id == conversation_id)).scalar_one_or_none()
        if conv is None:
            raise LookupError(f"Conversation {conversation_id} not found")
        shipment = db.execute(select(Shipment).where(Shipment.awb == conv.awb)).scalar_one()
        if conv.opted_out or shipment.opted_out:
            raise ValueError("Cannot message an opted-out customer")
        if not conv.human_takeover:
            self.takeover(db, conversation_id, operator)
        msg = _record_message(
            db,
            conv.id,
            "human_ops",
            text.strip(),
            {"operator": operator},
            language=conv.language,
        )
        _record_timeline(db, shipment.awb, conv.id, "ops", "OPS_REPLY_SENT", f"Reply by {operator}")
        db.commit()
        return {"conversation_id": conv.id, "state": conv.state, "text": msg.text}

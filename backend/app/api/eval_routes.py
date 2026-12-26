from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.schemas import (
    EvalMessageItem,
    EvalSendMessageRequest,
    EvalSendMessageResponse,
    EvalStartRequest,
    EvalStartResponse,
)
from app.conversations.orchestrator import ConversationOrchestrator
from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.session import get_db
from app.tms.schemas import TmsApiError

logger = get_logger("api.eval")
router = APIRouter(prefix="/api/eval", tags=["evaluation"])
orchestrator = ConversationOrchestrator()


def _require_eval_enabled() -> None:
    if not get_settings().enable_eval_endpoints:
        raise HTTPException(status_code=404, detail="Evaluation endpoints are disabled")


@router.post("/conversations", response_model=EvalStartResponse)
async def eval_start_conversation(
    payload: EvalStartRequest,
    db: Session = Depends(get_db),
    _: None = Depends(_require_eval_enabled),
) -> EvalStartResponse:
    try:
        result = await orchestrator.start_conversation(
            db,
            awb=payload.awb.strip(),
            tms_api_key=payload.tms_api_key.strip(),
            channel="eval_api",
            is_eval=True,
        )
    except TmsApiError as exc:
        logger.warning("eval_start_tms_error", awb=payload.awb, error_code=exc.error_code)
        status = exc.status_code if exc.status_code in (400, 401, 403, 404) else 502
        raise HTTPException(status_code=status, detail=f"TMS error: {exc.error_code}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return EvalStartResponse(
        conversation_id=result["conversation_id"],
        messages=[EvalMessageItem(text=m["text"]) for m in result["messages"]],
    )


@router.post("/conversations/{conversation_id}/messages", response_model=EvalSendMessageResponse)
async def eval_send_message(
    conversation_id: str,
    payload: EvalSendMessageRequest,
    db: Session = Depends(get_db),
    _: None = Depends(_require_eval_enabled),
) -> EvalSendMessageResponse:
    try:
        result = await orchestrator.handle_customer_message(
            db,
            conversation_id=conversation_id,
            text=payload.text,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Conversation not found") from exc
    except TmsApiError as exc:
        logger.warning("eval_message_tms_error", conversation_id=conversation_id, error_code=exc.error_code)
        raise HTTPException(status_code=502, detail=f"TMS error: {exc.error_code}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return EvalSendMessageResponse(
        messages=[EvalMessageItem(text=m["text"]) for m in result["messages"]]
    )

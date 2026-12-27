from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class EvalStartRequest(BaseModel):
    awb: str = Field(..., min_length=1, max_length=64)
    tms_api_key: str = Field(..., min_length=1, max_length=256)


class EvalMessageItem(BaseModel):
    text: str


class EvalStartResponse(BaseModel):
    conversation_id: str
    messages: list[EvalMessageItem]


class EvalSendMessageRequest(BaseModel):
    text: str = Field(..., max_length=4000)


class EvalSendMessageResponse(BaseModel):
    messages: list[EvalMessageItem]


class StartConversationRequest(BaseModel):
    awb: str = Field(..., min_length=1, max_length=64)
    tms_api_key: str | None = None
    channel: str = "whatsapp_web"


class SendCustomerMessageRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)


class TakeoverRequest(BaseModel):
    operator: str = Field(default="Ops Desk", min_length=1, max_length=128)


class OpsReplyRequest(BaseModel):
    operator: str = Field(default="Ops Desk", min_length=1, max_length=128)
    text: str = Field(..., min_length=1, max_length=4000)


class PollTmsRequest(BaseModel):
    tms_api_key: str | None = None
    max_pages: int = Field(default=2, ge=1, le=40)
    per_page: int = Field(default=50, ge=1, le=50)


class SandboxSeedRequest(BaseModel):
    tms_api_key: str | None = None
    reason_code: Literal[
        "CUSTOMER_NOT_REACHABLE",
        "ADDRESS_ISSUE",
        "CUSTOMER_REFUSED",
        "FUTURE_DELIVERY_REQUESTED",
        "COD_NOT_READY",
    ] = "CUSTOMER_NOT_REACHABLE"
    language: Literal["en", "hi", "hinglish", "ta"] = "en"
    customer_name: str = "Demo Customer"
    start_chat: bool = True


class BrandPolicyUpdateRequest(BaseModel):
    default_language: Literal["en", "hi", "hinglish", "ta"] = "en"
    allowed_slots: list[Literal["morning", "afternoon", "evening"]] = Field(
        default_factory=lambda: ["morning", "afternoon", "evening"],
        min_length=1,
        max_length=3,
    )
    reminder_enabled: bool = True

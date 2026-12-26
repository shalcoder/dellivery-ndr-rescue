from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

REASON_CODE_ALIASES: dict[str, str] = {
    "NOT_REACHABLE": "CUSTOMER_NOT_REACHABLE",
    "CUSTOMER_NOT_REACHABLE": "CUSTOMER_NOT_REACHABLE",
    "PHONE_NOT_REACHABLE": "CUSTOMER_NOT_REACHABLE",
    "ADDRESS_ISSUE": "ADDRESS_ISSUE",
    "BAD_ADDRESS": "ADDRESS_ISSUE",
    "INCOMPLETE_ADDRESS": "ADDRESS_ISSUE",
    "WRONG_ADDRESS": "ADDRESS_ISSUE",
    "CUSTOMER_REFUSED": "CUSTOMER_REFUSED",
    "REFUSED": "CUSTOMER_REFUSED",
    "NOT_ORDERED": "CUSTOMER_REFUSED",
    "FUTURE_DELIVERY_REQUESTED": "FUTURE_DELIVERY_REQUESTED",
    "FUTURE_DELIVERY": "FUTURE_DELIVERY_REQUESTED",
    "RESCHEDULE_REQUESTED": "FUTURE_DELIVERY_REQUESTED",
    "COD_NOT_READY": "COD_NOT_READY",
    "NO_CASH": "COD_NOT_READY",
}


def normalize_reason_code(raw: str | None) -> str:
    if not raw:
        return "CUSTOMER_NOT_REACHABLE"
    key = raw.strip().upper().replace(" ", "_").replace("-", "_")
    return REASON_CODE_ALIASES.get(key, key)


class TmsCustomer(BaseModel):
    name: str | None = None
    phone: str | None = None
    preferred_language: str | None = None


class TmsAddress(BaseModel):
    line1: str | None = None
    landmark: str | None = None
    city: str | None = None
    pincode: str | None = None


class TmsItem(BaseModel):
    sku: str | None = None
    name: str | None = None
    qty: int = 1


class TmsNdrEvent(BaseModel):
    ndr_id: str
    awb: str
    brand: str
    reason_code: str
    courier_remark: str | None = None
    attempt_no: int = 1
    attempted_at: str | None = None
    payment_mode: str = "COD"
    cod_amount: float = 0.0
    customer: TmsCustomer = Field(default_factory=TmsCustomer)
    address: TmsAddress = Field(default_factory=TmsAddress)
    items: list[TmsItem] = Field(default_factory=list)
    status: str | None = "open"


class TmsNdrPage(BaseModel):
    data: list[TmsNdrEvent] = Field(default_factory=list)
    page: int = 1
    per_page: int = 50
    total: int = 0
    next_page: int | None = None


class TmsNextAttempt(BaseModel):
    date: str
    slot: str


class TmsTimelineEntry(BaseModel):
    at: str
    event: str
    detail: str = ""


class TmsShipment(BaseModel):
    awb: str
    brand: str | None = None
    status: str
    payment_mode: str = "COD"
    cod_amount: float | None = None
    address: TmsAddress = Field(default_factory=TmsAddress)
    next_attempt: TmsNextAttempt | None = None
    payment_link: str | None = None
    opted_out: bool = False
    timeline: list[TmsTimelineEntry] = Field(default_factory=list)


class TmsPincodeResult(BaseModel):
    pincode: str
    valid: bool
    serviceable: bool


class TmsApiError(Exception):
    """Definitive HTTP error returned by the TMS (e.g., 4xx validation or opt-out conflict)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
        body: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code or "TMS_ERROR"
        self.body = body or {}


class TmsAmbiguousWriteError(Exception):
    """Raised when a mutating TMS request may have succeeded on the server but no clear response was received."""

    def __init__(
        self,
        message: str,
        *,
        idempotency_key: str,
        last_status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.idempotency_key = idempotency_key
        self.last_status_code = last_status_code

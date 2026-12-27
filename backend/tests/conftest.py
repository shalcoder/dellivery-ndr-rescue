from __future__ import annotations

from collections.abc import Generator
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import configure_database, get_session_factory, init_db
from app.main import create_app
from app.tms.schemas import (
    TmsAddress,
    TmsAmbiguousWriteError,
    TmsApiError,
    TmsCustomer,
    TmsNdrEvent,
    TmsNdrPage,
    TmsNextAttempt,
    TmsPincodeResult,
    TmsShipment,
    TmsTimelineEntry,
)


class FakeTmsClient:
    """In-memory TMS double with fault injection for deterministic testing."""

    def __init__(self, *, unserviceable_pincodes: set[str] | None = None) -> None:
        self.ndrs: dict[str, TmsNdrEvent] = {}
        self.shipments: dict[str, TmsShipment] = {}
        self.idempotency_cache: dict[str, TmsShipment] = {}
        self.write_calls: list[dict[str, Any]] = []
        self.unserviceable_pincodes = unserviceable_pincodes or {"999999", "000000"}
        # Fault injection queues: awb -> list of ("drop_after_apply" | "fail_before_apply" | "http_500_before")
        self.faults: list[str] = []

    def seed(
        self,
        awb: str = "DLVTEST001",
        *,
        brand: str = "Wakefit",
        reason_code: str = "CUSTOMER_NOT_REACHABLE",
        language: str | None = "en",
        cod_amount: float = 999.0,
        phone: str = "9876543210",
        city: str = "Bengaluru",
        pincode: str = "560038",
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.ndrs[awb] = TmsNdrEvent(
            ndr_id=f"NDR-{awb}",
            awb=awb,
            brand=brand,
            reason_code=reason_code,
            courier_remark="Test remark",
            attempt_no=1,
            attempted_at=now,
            payment_mode="COD",
            cod_amount=cod_amount,
            customer=TmsCustomer(name="Test Customer", phone=phone, preferred_language=language),
            address=TmsAddress(line1="12 Test Road", city=city, pincode=pincode),
            items=[],
        )
        self.shipments[awb] = TmsShipment(
            awb=awb,
            brand=brand,
            status="NDR",
            payment_mode="COD",
            cod_amount=cod_amount,
            address=TmsAddress(line1="12 Test Road", city=city, pincode=pincode),
            next_attempt=None,
            opted_out=False,
            timeline=[TmsTimelineEntry(at=now, event="DELIVERY_FAILED", detail=reason_code)],
        )

    async def get_ndr_page(
        self,
        *,
        status: str = "open",
        page: int = 1,
        per_page: int = 50,
        awb: str | None = None,
        correlation_id: str | None = None,
    ) -> TmsNdrPage:
        items = [self.ndrs[awb]] if awb and awb in self.ndrs else list(self.ndrs.values())
        start = (page - 1) * per_page
        chunk = items[start : start + per_page]
        next_page = page + 1 if start + per_page < len(items) else None
        return TmsNdrPage(data=chunk, page=page, per_page=per_page, total=len(items), next_page=next_page)

    async def get_ndr_by_awb(self, awb: str, *, correlation_id: str | None = None) -> TmsNdrEvent | None:
        return self.ndrs.get(awb)

    async def get_shipment(self, awb: str, *, correlation_id: str | None = None) -> TmsShipment:
        if awb not in self.shipments:
            raise TmsApiError("Shipment not found", status_code=404, error_code="NOT_FOUND")
        return self.shipments[awb].model_copy(deep=True)

    async def check_pincode(self, pincode: str, *, correlation_id: str | None = None) -> TmsPincodeResult:
        clean = pincode.strip()
        if not (clean.isdigit() and len(clean) == 6):
            return TmsPincodeResult(pincode=clean, valid=False, serviceable=False)
        if clean in self.unserviceable_pincodes:
            return TmsPincodeResult(pincode=clean, valid=True, serviceable=False)
        return TmsPincodeResult(pincode=clean, valid=True, serviceable=True)

    def _maybe_fault_before(self, idempotency_key: str) -> None:
        if self.faults and self.faults[0] == "fail_before_apply":
            self.faults.pop(0)
            raise TmsAmbiguousWriteError("Simulated timeout before apply", idempotency_key=idempotency_key)

    def _maybe_fault_after(self, idempotency_key: str) -> None:
        if self.faults and self.faults[0] == "drop_after_apply":
            self.faults.pop(0)
            raise TmsAmbiguousWriteError("Simulated dropped response after apply", idempotency_key=idempotency_key)

    async def schedule_reattempt(
        self,
        awb: str,
        *,
        date: str,
        slot: str,
        note: str,
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> TmsShipment:
        self.write_calls.append({"action": "reattempt", "awb": awb, "key": idempotency_key, "date": date, "slot": slot})
        if idempotency_key in self.idempotency_cache:
            return self.idempotency_cache[idempotency_key].model_copy(deep=True)
        ship = self.shipments[awb]
        if ship.opted_out:
            raise TmsApiError("Opted out", status_code=409, error_code="OPTED_OUT")
        if __import__("datetime").date.fromisoformat(date).weekday() == 6:
            raise TmsApiError("No deliveries on Sunday", status_code=422, error_code="SUNDAY")
        self._maybe_fault_before(idempotency_key)
        ship.status = "REATTEMPT_SCHEDULED"
        ship.next_attempt = TmsNextAttempt(date=date, slot=slot)
        ship.timeline.append(TmsTimelineEntry(at=datetime.now(timezone.utc).isoformat(), event="REATTEMPT_SCHEDULED", detail=f"{date} {slot}"))
        self.idempotency_cache[idempotency_key] = ship.model_copy(deep=True)
        self._maybe_fault_after(idempotency_key)
        return ship.model_copy(deep=True)

    async def update_address(
        self,
        awb: str,
        *,
        line1: str,
        landmark: str,
        city: str,
        pincode: str,
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> TmsShipment:
        self.write_calls.append({"action": "address", "awb": awb, "key": idempotency_key, "pincode": pincode, "landmark": landmark})
        if idempotency_key in self.idempotency_cache:
            return self.idempotency_cache[idempotency_key].model_copy(deep=True)
        if not (pincode.isdigit() and len(pincode) == 6) or pincode in self.unserviceable_pincodes:
            raise TmsApiError("Not serviceable", status_code=422, error_code="NOT_SERVICEABLE")
        self._maybe_fault_before(idempotency_key)
        ship = self.shipments[awb]
        ship.address = TmsAddress(line1=line1, landmark=landmark, city=city or ship.address.city, pincode=pincode)
        ship.timeline.append(TmsTimelineEntry(at=datetime.now(timezone.utc).isoformat(), event="ADDRESS_UPDATED", detail=pincode))
        self.idempotency_cache[idempotency_key] = ship.model_copy(deep=True)
        self._maybe_fault_after(idempotency_key)
        return ship.model_copy(deep=True)

    async def switch_to_prepaid(
        self,
        awb: str,
        *,
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> TmsShipment:
        self.write_calls.append({"action": "prepaid", "awb": awb, "key": idempotency_key})
        if idempotency_key in self.idempotency_cache:
            return self.idempotency_cache[idempotency_key].model_copy(deep=True)
        self._maybe_fault_before(idempotency_key)
        ship = self.shipments[awb]
        ship.payment_mode = "PREPAID_PENDING"
        ship.payment_link = f"https://pay.dellivery.example/{awb}"
        ship.timeline.append(TmsTimelineEntry(at=datetime.now(timezone.utc).isoformat(), event="PAYMENT_LINK_SENT", detail=ship.payment_link))
        self.idempotency_cache[idempotency_key] = ship.model_copy(deep=True)
        self._maybe_fault_after(idempotency_key)
        return ship.model_copy(deep=True)

    async def confirm_rto(
        self,
        awb: str,
        *,
        reason: str,
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> TmsShipment:
        self.write_calls.append({"action": "rto", "awb": awb, "key": idempotency_key, "reason": reason})
        if idempotency_key in self.idempotency_cache:
            return self.idempotency_cache[idempotency_key].model_copy(deep=True)
        self._maybe_fault_before(idempotency_key)
        ship = self.shipments[awb]
        ship.status = "RTO_CONFIRMED"
        ship.timeline.append(TmsTimelineEntry(at=datetime.now(timezone.utc).isoformat(), event="RTO_CONFIRMED", detail=reason))
        self.idempotency_cache[idempotency_key] = ship.model_copy(deep=True)
        self._maybe_fault_after(idempotency_key)
        return ship.model_copy(deep=True)

    async def opt_out(
        self,
        awb: str,
        *,
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> TmsShipment:
        self.write_calls.append({"action": "opt_out", "awb": awb, "key": idempotency_key})
        if idempotency_key in self.idempotency_cache:
            return self.idempotency_cache[idempotency_key].model_copy(deep=True)
        self._maybe_fault_before(idempotency_key)
        ship = self.shipments[awb]
        ship.opted_out = True
        ship.timeline.append(TmsTimelineEntry(at=datetime.now(timezone.utc).isoformat(), event="CUSTOMER_OPTED_OUT", detail=""))
        self.idempotency_cache[idempotency_key] = ship.model_copy(deep=True)
        self._maybe_fault_after(idempotency_key)
        return ship.model_copy(deep=True)

    async def create_sandbox_ndr(self, *, reason_code: str, language: str = "en", customer_name: str = "Demo", correlation_id: str | None = None) -> TmsNdrEvent:
        awb = f"DLVSB{len(self.ndrs) + 1:04d}"
        self.seed(awb=awb, reason_code=reason_code, language=language)
        return self.ndrs[awb]


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    db_file = tmp_path / "test.db"
    engine = configure_database(f"sqlite:///{db_file}")
    init_db(engine)
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


TEST_OPS_TOKEN = "test-ops-token-strong-012345"


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "api_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("ENABLE_EVAL_ENDPOINTS", "true")
    monkeypatch.setenv("OPS_API_TOKEN", TEST_OPS_TOKEN)
    get_settings.cache_clear()
    engine = configure_database(f"sqlite:///{db_file}")
    init_db(engine)
    app = create_app()
    with TestClient(app, headers={"Authorization": f"Bearer {TEST_OPS_TOKEN}"}) as tc:
        yield tc
    get_settings.cache_clear()


@pytest.fixture()
def monday_ref_date() -> date:
    # Monday so tomorrow (Tue) and day-after (Wed) are valid non-Sunday dates
    return date(2026, 12, 28)

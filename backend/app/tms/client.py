from __future__ import annotations

import asyncio
import random
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Protocol

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import hash_api_key
from app.tms.rate_limiter import RateLimiterProtocol, get_shared_rate_limiter
from app.tms.schemas import (
    TmsAmbiguousWriteError,
    TmsApiError,
    TmsNdrEvent,
    TmsNdrPage,
    TmsPincodeResult,
    TmsShipment,
)

logger = get_logger("tms.client")


class TmsClientProtocol(Protocol):
    async def get_ndr_page(
        self,
        *,
        status: str = "open",
        page: int = 1,
        per_page: int = 50,
        awb: str | None = None,
        correlation_id: str | None = None,
    ) -> TmsNdrPage: ...

    async def get_ndr_by_awb(self, awb: str, *, correlation_id: str | None = None) -> TmsNdrEvent | None: ...

    async def get_shipment(self, awb: str, *, correlation_id: str | None = None) -> TmsShipment: ...

    async def check_pincode(self, pincode: str, *, correlation_id: str | None = None) -> TmsPincodeResult: ...

    async def schedule_reattempt(
        self,
        awb: str,
        *,
        date: str,
        slot: str,
        note: str,
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> TmsShipment: ...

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
    ) -> TmsShipment: ...

    async def switch_to_prepaid(
        self,
        awb: str,
        *,
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> TmsShipment: ...

    async def confirm_rto(
        self,
        awb: str,
        *,
        reason: str,
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> TmsShipment: ...

    async def opt_out(
        self,
        awb: str,
        *,
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> TmsShipment: ...

    async def create_sandbox_ndr(
        self,
        *,
        reason_code: str,
        language: str,
        customer_name: str,
        correlation_id: str | None = None,
    ) -> TmsNdrEvent: ...


def _extract_error(response: httpx.Response) -> tuple[str, str, dict[str, Any]]:
    try:
        data = response.json()
    except ValueError:
        return f"HTTP_{response.status_code}", response.text[:200], {}
    if isinstance(data, dict) and isinstance(data.get("error"), dict):
        err = data["error"]
        return str(err.get("code") or f"HTTP_{response.status_code}"), str(err.get("message") or ""), data
    return f"HTTP_{response.status_code}", str(data)[:200], data if isinstance(data, dict) else {}


def _backoff_delay(attempt: int, retry_after_header: str | None = None) -> float:
    if retry_after_header:
        raw = retry_after_header.strip()
        try:
            return min(max(float(raw), 0.1), 15.0)
        except ValueError:
            try:
                target_dt = parsedate_to_datetime(raw)
                if target_dt.tzinfo is None:
                    target_dt = target_dt.replace(tzinfo=timezone.utc)
                delta = (target_dt - datetime.now(timezone.utc)).total_seconds()
                return min(max(delta, 0.1), 15.0)
            except (TypeError, ValueError):
                pass
    base = min(0.5 * (2**attempt), 8.0)
    jitter = random.uniform(0.05, 0.35)
    return base + jitter


class HttpxTmsClient:
    """Async HTTP client for the Dellivery TMS API with rate limiting, retries, and idempotency."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str | None = None,
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
        rate_limiter: RateLimiterProtocol | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        settings = get_settings()
        self.api_key = api_key
        self.key_id = hash_api_key(api_key)
        self.base_url = (base_url or settings.tms_base_url).rstrip("/")
        self.timeout_seconds = timeout_seconds or settings.tms_timeout_seconds
        self.max_retries = settings.tms_max_retries if max_retries is None else max_retries
        self.rate_limiter = rate_limiter or get_shared_rate_limiter(settings.tms_rate_limit_rpm)
        self._transport = transport

    def _headers(
        self,
        *,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        if correlation_id:
            headers["X-Correlation-Id"] = correlation_id
        return headers

    async def _request_get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        last_exc: Exception | None = None
        async with httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout_seconds,
            transport=self._transport,
        ) as client:
            for attempt in range(self.max_retries + 1):
                await self.rate_limiter.acquire(self.key_id)
                try:
                    resp = await client.get(
                        path,
                        params=params,
                        headers=self._headers(correlation_id=correlation_id),
                    )
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_exc = exc
                    logger.warning(
                        "tms_get_transport_error",
                        path=path,
                        attempt=attempt + 1,
                        error=type(exc).__name__,
                        correlation_id=correlation_id,
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(_backoff_delay(attempt))
                        continue
                    raise TmsApiError(
                        f"TMS GET failed after retries: {type(exc).__name__}",
                        error_code="TRANSPORT_ERROR",
                    ) from exc

                if resp.status_code == 429 or resp.status_code >= 500:
                    code, msg, body = _extract_error(resp)
                    logger.warning(
                        "tms_get_retryable_status",
                        path=path,
                        status_code=resp.status_code,
                        error_code=code,
                        attempt=attempt + 1,
                        correlation_id=correlation_id,
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(_backoff_delay(attempt, resp.headers.get("Retry-After")))
                        continue
                    raise TmsApiError(
                        msg or f"TMS returned {resp.status_code}",
                        status_code=resp.status_code,
                        error_code=code,
                        body=body,
                    )

                if resp.status_code >= 400:
                    code, msg, body = _extract_error(resp)
                    raise TmsApiError(
                        msg or f"TMS returned {resp.status_code}",
                        status_code=resp.status_code,
                        error_code=code,
                        body=body,
                    )

                try:
                    data = resp.json()
                except ValueError as exc:
                    raise TmsApiError(
                        "TMS returned malformed JSON response",
                        status_code=resp.status_code,
                        error_code="MALFORMED_RESPONSE",
                    ) from exc
                if not isinstance(data, dict):
                    raise TmsApiError(
                        "TMS returned unexpected JSON shape",
                        status_code=resp.status_code,
                        error_code="MALFORMED_RESPONSE",
                    )
                return data

        raise TmsApiError(f"TMS GET exhausted retries: {last_exc}", error_code="RETRY_EXHAUSTED")

    async def _request_write(
        self,
        path: str,
        *,
        payload: dict[str, Any],
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Execute a single mutating POST request with Idempotency-Key.
        On 429 we retry safely because rate limiting rejected before execution.
        On timeout, connection reset, or 5xx we raise TmsAmbiguousWriteError so the caller
        reconciles actual shipment state before deciding whether to retry with the same key.
        """
        async with httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout_seconds,
            transport=self._transport,
        ) as client:
            for rate_attempt in range(self.max_retries + 1):
                await self.rate_limiter.acquire(self.key_id)
                try:
                    resp = await client.post(
                        path,
                        json=payload,
                        headers=self._headers(
                            idempotency_key=idempotency_key,
                            correlation_id=correlation_id,
                        ),
                    )
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    logger.warning(
                        "tms_write_ambiguous_transport",
                        path=path,
                        error=type(exc).__name__,
                        idempotency_key=idempotency_key,
                        correlation_id=correlation_id,
                    )
                    raise TmsAmbiguousWriteError(
                        f"TMS write transport failure ({type(exc).__name__}); outcome unknown",
                        idempotency_key=idempotency_key,
                    ) from exc

                if resp.status_code == 429:
                    logger.warning(
                        "tms_write_rate_limited",
                        path=path,
                        attempt=rate_attempt + 1,
                        idempotency_key=idempotency_key,
                        correlation_id=correlation_id,
                    )
                    if rate_attempt < self.max_retries:
                        await asyncio.sleep(_backoff_delay(rate_attempt, resp.headers.get("Retry-After")))
                        continue
                    raise TmsApiError(
                        "TMS rate limit exhausted",
                        status_code=429,
                        error_code="RATE_LIMITED",
                    )

                if resp.status_code >= 500:
                    code, msg, _ = _extract_error(resp)
                    logger.warning(
                        "tms_write_ambiguous_5xx",
                        path=path,
                        status_code=resp.status_code,
                        error_code=code,
                        idempotency_key=idempotency_key,
                        correlation_id=correlation_id,
                    )
                    raise TmsAmbiguousWriteError(
                        f"TMS write returned {resp.status_code} ({msg}); outcome unknown",
                        idempotency_key=idempotency_key,
                        last_status_code=resp.status_code,
                    )

                if resp.status_code >= 400:
                    code, msg, body = _extract_error(resp)
                    raise TmsApiError(
                        msg or f"TMS write rejected ({resp.status_code})",
                        status_code=resp.status_code,
                        error_code=code,
                        body=body,
                    )

                try:
                    data = resp.json()
                except ValueError as exc:
                    raise TmsAmbiguousWriteError(
                        "TMS write returned malformed JSON; outcome unknown",
                        idempotency_key=idempotency_key,
                        last_status_code=resp.status_code,
                    ) from exc
                if not isinstance(data, dict):
                    raise TmsAmbiguousWriteError(
                        "TMS write returned unexpected JSON shape; outcome unknown",
                        idempotency_key=idempotency_key,
                        last_status_code=resp.status_code,
                    )
                return data

        raise TmsApiError("TMS write rate limit retries exhausted", status_code=429, error_code="RATE_LIMITED")

    async def get_ndr_page(
        self,
        *,
        status: str = "open",
        page: int = 1,
        per_page: int = 50,
        awb: str | None = None,
        correlation_id: str | None = None,
    ) -> TmsNdrPage:
        params: dict[str, Any] = {"page": page, "per_page": per_page}
        if awb:
            params["awb"] = awb
        else:
            params["status"] = status
        raw = await self._request_get("/v1/ndr", params=params, correlation_id=correlation_id)
        return TmsNdrPage.model_validate(raw)

    async def get_ndr_by_awb(self, awb: str, *, correlation_id: str | None = None) -> TmsNdrEvent | None:
        page = await self.get_ndr_page(awb=awb, page=1, per_page=10, correlation_id=correlation_id)
        for item in page.data:
            if item.awb == awb:
                return item
        return page.data[0] if page.data else None

    async def get_shipment(self, awb: str, *, correlation_id: str | None = None) -> TmsShipment:
        raw = await self._request_get(f"/v1/shipments/{awb}", correlation_id=correlation_id)
        return TmsShipment.model_validate(raw)

    async def check_pincode(self, pincode: str, *, correlation_id: str | None = None) -> TmsPincodeResult:
        clean = pincode.strip()
        if not clean.isdigit():
            return TmsPincodeResult(pincode=clean, valid=False, serviceable=False)
        try:
            raw = await self._request_get(f"/v1/pincodes/{clean}", correlation_id=correlation_id)
            return TmsPincodeResult.model_validate(raw)
        except TmsApiError as exc:
            if exc.status_code == 404:
                return TmsPincodeResult(pincode=clean, valid=False, serviceable=False)
            raise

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
        raw = await self._request_write(
            f"/v1/shipments/{awb}/reattempt",
            payload={"date": date, "slot": slot, "note": note},
            idempotency_key=idempotency_key,
            correlation_id=correlation_id,
        )
        return TmsShipment.model_validate(raw)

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
        raw = await self._request_write(
            f"/v1/shipments/{awb}/address",
            payload={"line1": line1, "landmark": landmark, "city": city, "pincode": pincode},
            idempotency_key=idempotency_key,
            correlation_id=correlation_id,
        )
        return TmsShipment.model_validate(raw)

    async def switch_to_prepaid(
        self,
        awb: str,
        *,
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> TmsShipment:
        raw = await self._request_write(
            f"/v1/shipments/{awb}/payment-mode",
            payload={"mode": "prepaid"},
            idempotency_key=idempotency_key,
            correlation_id=correlation_id,
        )
        return TmsShipment.model_validate(raw)

    async def confirm_rto(
        self,
        awb: str,
        *,
        reason: str,
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> TmsShipment:
        raw = await self._request_write(
            f"/v1/shipments/{awb}/rto",
            payload={"reason": reason},
            idempotency_key=idempotency_key,
            correlation_id=correlation_id,
        )
        return TmsShipment.model_validate(raw)

    async def opt_out(
        self,
        awb: str,
        *,
        idempotency_key: str,
        correlation_id: str | None = None,
    ) -> TmsShipment:
        raw = await self._request_write(
            f"/v1/shipments/{awb}/opt-out",
            payload={},
            idempotency_key=idempotency_key,
            correlation_id=correlation_id,
        )
        return TmsShipment.model_validate(raw)

    async def create_sandbox_ndr(
        self,
        *,
        reason_code: str,
        language: str = "en",
        customer_name: str = "Demo Customer",
        correlation_id: str | None = None,
    ) -> TmsNdrEvent:
        async with httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout_seconds,
            transport=self._transport,
        ) as client:
            for attempt in range(self.max_retries + 1):
                await self.rate_limiter.acquire(self.key_id)
                try:
                    resp = await client.post(
                        "/v1/sandbox/ndr",
                        json={
                            "reason_code": reason_code,
                            "language": language,
                            "customer_name": customer_name,
                        },
                        headers=self._headers(correlation_id=correlation_id),
                    )
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    if attempt < self.max_retries:
                        await asyncio.sleep(_backoff_delay(attempt))
                        continue
                    raise TmsApiError(
                        f"Sandbox NDR transport error: {type(exc).__name__}",
                        error_code="TRANSPORT_ERROR",
                    ) from exc
                if resp.status_code == 429 or resp.status_code >= 500:
                    if attempt < self.max_retries:
                        await asyncio.sleep(_backoff_delay(attempt, resp.headers.get("Retry-After")))
                        continue
                if resp.status_code >= 400:
                    code, msg, body = _extract_error(resp)
                    raise TmsApiError(msg, status_code=resp.status_code, error_code=code, body=body)
                return TmsNdrEvent.model_validate(resp.json())
        raise TmsApiError("Failed to create sandbox NDR", error_code="RETRY_EXHAUSTED")

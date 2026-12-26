# Dellivery TMS Sandbox API Contract

**Base URL**: `https://d2fx6o52qv8n2b.cloudfront.net`
**Authentication**: `Authorization: Bearer <TMS_API_KEY>` on every endpoint.
**Verified Client Implementation**: `backend/app/tms/client.py` (`HttpxTmsClient`) and `backend/app/tms/schemas.py`.

---

## 1. Rate Limiting & Reliability Characteristics

- **Hard Rate Limit**: **30 requests per minute (RPM)** per API key.
  - Our application enforces **`28 RPM`** (`TMS_RATE_LIMIT_RPM=28`) per hashed API key across both the API server and persistent worker via `DatabaseSlidingWindowRateLimiter` (`rate_limit_buckets`, `rate_limit_entries`) to reserve headroom for bursts and reconciliation reads.
  - Exceeding 30 RPM returns HTTP `429` (`Retry-After` honored when present).
- **Flaky `500` Failures**:
  - The live sandbox intermittently returns HTTP `500`:
    ```json
    {"error": {"code": "INTERNAL", "message": "Upstream timeout"}}
    ```
  - **Reads (`GET`)** are safe to retry with exponential backoff + jitter.
  - **Writes (`POST`)** are **NOT** blindly retried on `5xx` or network timeout.
- **Dropped Webhooks**:
  - TMS webhooks (`ndr.created`) can drop events. Paginated polling (`GET /v1/ndr`) is mandatory alongside `POST /api/webhooks/tms`.

---

## 2. Read Endpoints (`GET`)

### 2.1 List / Filter NDR Events
- **Path**: `GET /v1/ndr`
- **Query Parameters**:
  - `status`: e.g. `open`
  - `page`: `1`-indexed page number (default `1`)
  - `per_page`: max `50`
  - `awb`: optional exact AWB filter
- **Response (`200 OK`)**:
  ```json
  {
    "data": [
      {
        "ndr_id": "NDR-0001",
        "awb": "DLV0000000001",
        "brand": "ExampleBrand",
        "reason_code": "CUSTOMER_NOT_REACHABLE",
        "courier_remark": "Phone switched off",
        "attempt_no": 1,
        "attempted_at": "2026-12-28T06:30:00Z",
        "payment_mode": "COD",
        "cod_amount": 799.0,
        "customer": {
          "name": "Synthetic Customer",
          "phone": "******0000",
          "preferred_language": "en"
        },
        "address": {
          "line1": "10 Sample Lane",
          "landmark": "Near Metro Gate",
          "city": "Bengaluru",
          "pincode": "560038"
        },
        "items": [{"sku": "SKU-1", "name": "Item", "qty": 1}],
        "status": "open"
      }
    ],
    "page": 1,
    "per_page": 50,
    "total": 100,
    "next_page": 2
  }
  ```

### 2.2 Get Shipment State & Timeline
- **Path**: `GET /v1/shipments/{awb}`
- **Response (`200 OK`)**:
  ```json
  {
    "awb": "DLV0000000001",
    "brand": "ExampleBrand",
    "status": "NDR",
    "payment_mode": "COD",
    "cod_amount": 799.0,
    "address": {
      "line1": "10 Sample Lane",
      "landmark": "Near Metro Gate",
      "city": "Bengaluru",
      "pincode": "560038"
    },
    "next_attempt": {"date": "2026-12-29", "slot": "morning"},
    "payment_link": null,
    "opted_out": false,
    "timeline": [
      {"at": "2026-12-28T06:30:00Z", "event": "DELIVERY_FAILED", "detail": "CUSTOMER_NOT_REACHABLE"}
    ]
  }
  ```
  - `next_attempt` and `payment_link` are `null` / omitted until scheduled or switched to prepaid.

### 2.3 Validate Pincode Serviceability
- **Path**: `GET /v1/pincodes/{pincode}`
- **Response (`200 OK`)**:
  ```json
  {"pincode": "560038", "valid": true, "serviceable": true}
  ```
- **Non-numeric / malformed pincode**: Returns HTTP `404` (handled cleanly by `HttpxTmsClient.check_pincode` as `valid=false, serviceable=false`).

---

## 3. Mutating Endpoints (`POST`) & `Idempotency-Key` Semantics

All mutating shipment endpoints **must** send:
- `Idempotency-Key: dlv-<action>-<sha256_prefix_28>` (computed deterministically from `awb | conversation_id | action_type | canonical_payload`)
- `X-Correlation-Id: <correlation_id>` (for distributed tracing)

If `Idempotency-Key` is omitted, the TMS will duplicate actions (e.g., double-booking courier reattempts). Reusing the exact same `Idempotency-Key` after an upstream timeout lets the TMS deduplicate safely.

| Action | Endpoint | Request Payload | Expected TMS Outcome |
|---|---|---|---|
| **Schedule Reattempt** | `POST /v1/shipments/{awb}/reattempt` | `{"date": "YYYY-MM-DD", "slot": "morning\|afternoon\|evening", "note": "..."}` | `status: "REATTEMPT_SCHEDULED"`, `next_attempt` populated |
| **Update Address** | `POST /v1/shipments/{awb}/address` | `{"line1": "...", "landmark": "...", "city": "...", "pincode": "560038"}` | `address` updated to new fields |
| **Switch to Prepaid** | `POST /v1/shipments/{awb}/payment-mode` | `{"mode": "prepaid"}` | `payment_mode: "PREPAID_PENDING"`, official `payment_link` returned (or fetched via `GET /v1/shipments/{awb}`) |
| **Confirm RTO** | `POST /v1/shipments/{awb}/rto` | `{"reason": "customer_refused\|not_ordered"}` | `status: "RTO_CONFIRMED"` |
| **Customer Opt-Out** | `POST /v1/shipments/{awb}/opt-out` | `{}` | `opted_out: true` |

### 3.1 Definitive 4xx Rejection Codes
- `422` `SUNDAY`: Requested reattempt date falls on a Sunday in IST. Do not retry; re-prompt customer with valid non-Sunday dates.
- `422` `NOT_SERVICEABLE`: Pincode is invalid or outside Dellivery's serviceable network. Do not retry; transition to `AWAITING_PINCODE_CORRECTION`.
- `409` `OPTED_OUT`: Shipment/customer is already opted out. Transition locally to `OPTED_OUT` and suppress further messaging.

### 3.2 Sandbox Seeding Endpoint (Testing & Demo Only)
- **Path**: `POST /v1/sandbox/ndr`
- **Payload**:
  ```json
  {
    "reason_code": "CUSTOMER_NOT_REACHABLE",
    "language": "en",
    "customer_name": "Demo Customer"
  }
  ```
- **Response (`200/201`)**: Returns a freshly minted `TmsNdrEvent` with a new `awb` and `ndr_id` for live sandbox testing.

---

## 4. Reconciliation-Before-Retry Protocol

Implemented in `TmsOperationExecutor` (`backend/app/tms/operations.py`) and backed by `outbox_jobs` (`backend/app/tms/outbox.py`):

1. **Persist before I/O**: Create/load `TmsOperation` (unique `idempotency_key`) and `OutboxJob` (`dedupe_key`) in the DB before sending any HTTP request.
2. **Dispatch once**: `HttpxTmsClient._request_write` executes `POST` with `Idempotency-Key`.
   - On `429`: safely retries after `Retry-After` / backoff (rejected before execution).
   - On `4xx` (`409`, `422`, etc.): records `failed` in `tms_operations` and raises `TmsApiError`.
   - On `5xx` or timeout/transport reset: raises `TmsAmbiguousWriteError` (never blind-retrying the `POST`).
3. **Reconcile via `GET` first**: `TmsOperationExecutor._reconcile` calls `GET /v1/shipments/{awb}` and checks `_matches_expected_state(action_type, payload, current)`:
   - If the state already reflects the write -> marks `TmsOperation` `reconciled_succeeded` and returns success without re-POSTing.
   - If not applied (`reconciled_not_applied`) -> retries the `POST` using the **exact same `Idempotency-Key`**.
4. **Outbox fallback on prolonged TMS outage**: If inline reconciliation attempts are exhausted, the API escalates the conversation cleanly (`ESCALATED_OPS`) and returns the `OutboxJob` to `pending` with backoff so `python -m app.worker` finishes reconciliation asynchronously without losing the write.

# ADR 002: Transactional Outbox and Idempotent TMS Reconciliation

- **Status**: Accepted
- **Date**: 2026-12-26

## Context

The Dellivery TMS sandbox exhibits flaky HTTP `500` responses (`INTERNAL Upstream timeout`) and drops webhook events. Additionally, retrying a mutating `POST` write without `Idempotency-Key` causes courier double-booking (penalized by ops). At the same time, the competition evaluator endpoints (`POST /api/eval/conversations/{id}/messages`) require TMS write-back to complete synchronously before the HTTP response returns.

## Decision

We combine an **idempotent operation ledger (`tms_operations`)**, **reconcile-before-retry execution (`TmsOperationExecutor`)**, and a **transactional outbox (`outbox_jobs`) drained by a persistent worker (`python -m app.worker`)**:

1. **Atomic Enqueue**: When a consequential action is confirmed (or `STOP` is received), `enqueue_tms_write_job` inserts/reuses both `TmsOperation` (with deterministic `idempotency_key = dlv-{action}-{sha256[:28]}`) and `OutboxJob` (`dedupe_key = tms_write:{idempotency_key}`) inside the same SQL transaction as the conversation/shipment state change.
2. **Race-Free Inline Flush for Synchronous Endpoints**: Eval endpoints and interactive chat pass `claim_for_inline=True`, creating/claiming the `OutboxJob` already in `status="processing"` (`locked_by="inline:{correlation_id}"`) before committing, then calling `flush_outbox_job` immediately.
3. **Reconcile-Before-Retry (`TmsOperationExecutor`)**:
   - On `5xx` or network timeout, `HttpxTmsClient` raises `TmsAmbiguousWriteError`.
   - `TmsOperationExecutor` immediately queries `GET /v1/shipments/{awb}` (`_matches_expected_state`). If the write actually landed on TMS, it marks `reconciled_succeeded` without re-POSTing; otherwise it retries using the **exact same `Idempotency-Key`**.
4. **Worker Recovery & Periodic NDR Polling**:
   - If inline reconciliation exhausts during a sustained TMS outage, the API transitions the conversation cleanly (`ESCALATED_OPS`) and returns the `OutboxJob` to `pending` with exponential backoff (`available_at`) so `python -m app.worker` finishes reconciliation asynchronously.
   - `worker.py` uses `FOR UPDATE SKIP LOCKED` on PostgreSQL (atomic conditional `UPDATE` on SQLite), reclaims stale `processing` locks after `worker_lock_timeout_seconds`, moves exhausted jobs to `dead_letter`, and runs periodic `poll_open_ndrs` to cover dropped webhooks.

## Consequences

- **Positive**: Zero lost writes on API crashes, zero double-bookings across retries or inline/worker races, synchronous completion for competition eval endpoints, and automatic background recovery during TMS outages.
- **Negative**: Requires running a separate Render Starter Worker process alongside the API service and maintaining `outbox_jobs` monitoring (`/api/health`).

## Alternatives Rejected

1. **In-Process `FastAPI BackgroundTasks` Only**: Rejected because in-memory tasks are lost on container restart/deploy and provide no cross-process lock reclamation or dead-letter audit trail.
2. **Always Async Outbox (No Inline Flush)**: Rejected because `POST /api/eval/conversations/{id}/messages` must complete TMS write-back before returning its HTTP response.
3. **Blind `POST` Retry Without `GET` Reconciliation**: Rejected because an interrupted `500`/timeout may have already mutated TMS state; verifying via `GET` prevents redundant writes and accurately records `reconciled_succeeded` metrics.

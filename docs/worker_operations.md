# Worker Operations & Transactional Outbox Guide

**Service Definition:** `dellivery-ndr-worker` in [render.yaml](../render.yaml)  
**Entrypoint:** `python -m app.worker` ([backend/app/worker.py](../backend/app/worker.py), [backend/start-worker.sh](../backend/start-worker.sh))  
**Outbox Implementation:** [backend/app/tms/outbox.py](../backend/app/tms/outbox.py)

---

## 1. Architecture & Guarantees

1. **Same database, same configuration:** API and worker share Supabase PostgreSQL (`DATABASE_URL`) and coordinate outbound TMS traffic via `DatabaseSlidingWindowRateLimiter` (`28 RPM/key` across both processes).
2. **Database-safe claiming (no duplicate execution):**
   - PostgreSQL: `SELECT ... FROM outbox_jobs WHERE job_type='tms_write' AND status='pending' AND available_at <= now() ORDER BY available_at, id FOR UPDATE SKIP LOCKED LIMIT 1`.
   - SQLite (local tests): atomic conditional `UPDATE ... WHERE id=? AND status='pending'`.
3. **Inline claiming prevents API↔Worker races:** Evaluation and customer-chat endpoints call `enqueue_tms_write_job(..., claim_for_inline=True)`, inserting the job directly in `status='processing'` locked by `inline:<corr_id>` so a concurrent worker never steals an active inline request.
4. **Reconciliation before retry (ambiguous TMS writes):**
   - `TmsOperation` is persisted before network I/O with a deterministic `Idempotency-Key`.
   - Timeouts, connection resets, `5xx`, and malformed JSON responses on `POST` raise `TmsAmbiguousWriteError` (never blindly re-POSTed).
   - `TmsOperationExecutor._reconcile()` calls `GET /v1/shipments/{awb}` first; if the target state is already present, the operation is marked `reconciled_succeeded` with zero duplicate writes.
5. **Exponential backoff with bounded jitter & dead-lettering:**
   - `_backoff_seconds(attempts) = min(300, 5 * 2^max(1, attempts)) + uniform(0, min(base * 0.25, 15))`.
   - After `WORKER_MAX_ATTEMPTS` (default `5`), jobs transition to `dead_letter` and are visible via `GET /api/ops/outbox?status=dead_letter` and `GET /api/health` (`outbox_dead_letter`).
6. **Stale-lock recovery:** Each tick runs `reclaim_stale_jobs(lock_timeout_seconds=WORKER_LOCK_TIMEOUT_SECONDS)` to requeue or dead-letter jobs left in `processing` after a crash.
7. **Graceful shutdown:** Handles `SIGINT` and `SIGTERM` via `asyncio.Event`, finishing the current DB commit and writing `worker_status="stopped"` into `sync_cursors`.
8. **Zero plaintext secrets in outbox:** `OutboxJob.payload_json` stores only `{action_type, payload, outcome_label}`. The worker decrypts `tms_key_enc` at runtime using `SECRET_KEY` or falls back to `TMS_API_KEY`.

---

## 2. Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | *(required)* | Shared PostgreSQL URL (`sslmode=require` auto-applied for Supabase) |
| `SECRET_KEY` | *(required in prod)* | Fernet key source used to decrypt per-shipment `tms_key_enc` |
| `TMS_BASE_URL` | `https://d2fx6o52qv8n2b.cloudfront.net` | Dellivery TMS base URL |
| `TMS_API_KEY` | *(required for polling)* | Default tenant TMS Bearer key |
| `TMS_RATE_LIMIT_RPM` | `28` | Shared per-key RPM limit (headroom below TMS 30 RPM cap) |
| `WORKER_POLL_INTERVAL_SECONDS` | `2.0` | Sleep between ticks |
| `WORKER_NDR_POLL_INTERVAL_SECONDS` | `60.0` | Cadence for paginated `GET /v1/ndr` recovery polling |
| `WORKER_LOCK_TIMEOUT_SECONDS` | `120` | Stale `processing` lock recovery threshold |
| `WORKER_MAX_ATTEMPTS` | `5` | Max retries before `dead_letter` |
| `WORKER_HEARTBEAT_STALE_SECONDS` | `180` | Staleness threshold used by `/api/health` (`worker_healthy`) |

---

## 3. Monitoring Signals (`GET /api/health` & `GET /api/ops/outbox`)

- `worker_heartbeat` (`sync_cursors`): updated every tick.
- `worker_last_success` (`sync_cursors`): updated when at least one job succeeds or NDR poll completes.
- `worker_status` (`sync_cursors` / derived): `running`, `stale` (if age > `WORKER_HEARTBEAT_STALE_SECONDS`), `stopped`, or `not_started`.
- `worker_healthy` (`bool`): `true` only when heartbeat age `<= WORKER_HEARTBEAT_STALE_SECONDS`.
- `outbox_pending`, `outbox_failed`, `outbox_dead_letter`: real-time SQL counts across `outbox_jobs`.
- `GET /api/ops/outbox?status=dead_letter` (Bearer `OPS_API_TOKEN` required): inspect stuck or failed jobs.

---

## 4. Current Production Hosting Status (Honest Disclosure)

- **Render Free Tier Limitation:** Creating `dellivery-ndr-worker` (`plan: starter`) returned **HTTP 402** (no billing card attached to Render account).
- **Current live state:** Only `dellivery-ndr-api` (Render Free) is deployed on Render. `worker_last_heartbeat` (`2026-12-26T15:18:31Z`) in Supabase reflects the earlier local worker verification run. With the new stale-heartbeat check, `/api/health` honestly reports `worker_healthy: false` and `worker_status: "stale"` until the worker is started on a paid Render Starter plan or another always-on container host.
- **No public worker trigger exposed:** We intentionally did **not** expose an unauthenticated HTTP cron endpoint to fake worker execution.
- **Evaluation API impact:** `POST /api/eval/conversations` and `POST /api/eval/conversations/{id}/messages` execute inline-claimed outbox jobs synchronously before returning, so evaluator correctness does not wait on a background tick. A persistent worker is required for asynchronous retry of unresolved ambiguous writes and periodic `GET /v1/ndr` polling.

---

## 5. Runbook Procedures

### Starting the Worker
```bash
# Local or container host (same env as API)
cd backend
python -m app.worker
```
On Render (after enabling billing on Starter): `render blueprint sync` or deploy `dellivery-ndr-worker` from `render.yaml` (`dockerCommand: /app/start-worker.sh`).

### Recovering a `dead_letter` Job
1. Query `GET /api/ops/outbox?status=dead_letter` (with Bearer `OPS_API_TOKEN`).
2. Check actual shipment state in TMS (`POST /api/shipments/{awb}/sync`).
3. If the action is **already applied** in TMS, leave the shipment resolved and do not requeue.
4. If **not applied** and still valid for the customer, resolve manually via the Operations Desk or requeue after correcting the root cause (e.g., missing key, invalid pincode).

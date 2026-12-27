# Operations & Deployment Runbook — Dellivery NDR Rescue

## 1. Local Development Setup

### Prerequisites
- Python **3.12+** (verified on Python 3.14.2)
- Node.js **20+** & npm
- PostgreSQL **16+** (Supabase Pro in deployment; SQLite with WAL mode supported locally)

### 1.1 Environment Configuration
1. Copy `.env.example` to `.env` at the repository root (never commit `.env`):
   - Set `DATABASE_URL` (e.g. `sqlite:///./dellivery_ndr.db` for local dev or `postgresql+psycopg://...` for PostgreSQL).
   - Set `SECRET_KEY` to a strong random string (`>= 32` bytes).
   - Set `TMS_API_KEY` for live sandbox testing (`https://d2fx6o52qv8n2b.cloudfront.net`).
   - Leave `LLM_PROVIDER=none` for deterministic offline execution, or set `LLM_PROVIDER=gemini`, `LLM_API_KEY=<key>`, and `LLM_MODEL=gemini-2.5-flash` to enable Gemini structured-output fallback.
   - Ensure `ENABLE_EVAL_ENDPOINTS=true` when running evaluation tests.

### 1.2 Backend Setup, Migrations, API & Persistent Worker
From `backend/`:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt

# 1. Apply Alembic schema migrations (all 12 tables including outbox_jobs, rate_limit_*, brand_policies)
python -m alembic upgrade head

# 2. Start the FastAPI server (Terminal 1)
uvicorn app.main:app --reload --port 8000

# 3. Start the persistent background worker (Terminal 2)
python -m app.worker
```

### 1.3 Frontend Setup (Terminal 3)
From `frontend/`:

```bash
npm install
npm run dev
```

- Frontend Dev URL: `http://localhost:5173`
- Backend Health URL: `http://localhost:8000/api/health`
- Local OpenAPI Docs: `http://localhost:8000/docs` (automatically disabled when `APP_ENV=production`)

---

## 2. Verification Commands

Run these from the repository root / module folders before shipping:

```bash
# 1. Alembic migration smoke check (backend/)
cd backend
python -m alembic upgrade head

# 2. Lint check
python -m ruff check app tests

# 3. Full Pytest suite
python -m pytest -v

# 4. 300-case deterministic offline evaluation harness (updates docs/eval_report.json)
python -m app.eval_harness.runner

# 5. Frontend TypeScript + Vite production build (frontend/)
cd ../frontend
npm install
npm run build
```

---

## 3. Production Deployment Architecture

| Component | Platform | Build / Start Command | Health / Notes |
|---|---|---|---|
| **PostgreSQL** | **Supabase Pro** | Managed PostgreSQL 16+ | Run migrations via `alembic upgrade head`. Enable SSL (`?sslmode=require`). |
| **Backend API** | **Render Free** (or Starter) | Docker (`backend/Dockerfile`) running `backend/start-api.sh` (`alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}`) | `healthCheckPath: /api/health`. Set `ENABLE_EMBEDDED_WORKER=true` on Free tier single-container deploys. |
| **Background Worker** | **Render Starter Worker** (optional on Free) | Docker (`backend/Dockerfile`) running `backend/start-worker.sh` (`python -m app.worker`) | Shares the same PostgreSQL `SKIP LOCKED` outbox and 28 RPM limiter; set `ENABLE_EMBEDDED_WORKER=false` when running separately. |
| **Frontend** | **Vercel** | `vercel.json`: `npm ci && npm run build`, output `frontend/dist` | Set `VITE_API_BASE_URL` to the Render API URL; SPA rewrites to `/index.html` |

### Required Production Environment Variables
- **Render API & Worker**:
  - `APP_ENV=production`
  - `DATABASE_URL` (Supabase Pro connection string)
  - `SECRET_KEY` (32+ byte secret)
  - `CORS_ORIGINS` (Vercel production domain)
  - `ENABLE_EVAL_ENDPOINTS=true` (while competition evaluator runs; disable after competition if desired)
  - `OPS_API_TOKEN` (required in production, `>= 16` chars — startup fails fast if missing/blank; protects `/api/metrics`, `/api/shipments*`, `/api/tms/poll`, `/api/sandbox/seed`, `/api/conversations/*/takeover|release|ops-reply|reminder`, `/api/ops/*`)
  - `JUDGE_OPS_TOKEN` / `JUDGE_OPS_TOKEN_EXPIRES_AT` (optional time-bounded demo token, e.g. `2027-01-31T18:29:59+00:00`, auto-rejected after expiry)
  - `ENABLE_EMBEDDED_WORKER` (`false` by default; `true` on Render Free single-container deployments)
  - `TMS_BASE_URL=https://d2fx6o52qv8n2b.cloudfront.net`
  - `TMS_API_KEY`, `TMS_RATE_LIMIT_RPM=28`
  - `RATE_LIMITER_BACKEND=auto` (resolves to `database` on PostgreSQL)
  - `LLM_PROVIDER=gemini` (or `none`), `LLM_API_KEY`, `LLM_MODEL=gemini-2.5-flash`
  - `WORKER_POLL_INTERVAL_SECONDS=2.0`, `WORKER_NDR_POLL_INTERVAL_SECONDS=60.0`, `WORKER_LOCK_TIMEOUT_SECONDS=120`, `WORKER_MAX_ATTEMPTS=5`, `WORKER_HEARTBEAT_STALE_SECONDS=180`
- **Vercel Frontend**:
  - `VITE_API_BASE_URL=https://<render-api-service>.onrender.com`
  - `VITE_DEMO_OPS_TOKEN` (optional; pre-fills the expiring judge token in the unlock modal — never use your primary `OPS_API_TOKEN` here)
  - `VITE_DEMO_OPS_EXPIRES_LABEL=31 Jan 2027`

---

## 4. Monitoring & Health Diagnostics

Query `GET /api/health`:
```json
{
  "status": "ok",
  "database": "connected",
  "environment": "production",
  "eval_endpoints_enabled": true,
  "llm_provider": "gemini",
  "tms_rate_limit_rpm": 28,
  "today_ist": "2026-12-27",
  "rate_limiter_backend": "database",
  "outbox_pending": 0,
  "outbox_failed": 0,
  "outbox_dead_letter": 0,
  "worker_last_heartbeat": "2026-12-27T09:31:51.553181+00:00",
  "worker_last_success": "2026-12-27T09:31:37.452679+00:00",
  "worker_status": "running",
  "worker_healthy": true
}
```

Key signals to watch:
- **`status == "degraded"`**: Database connectivity failed or schema is unmigrated. Check Supabase connection pooling / `alembic upgrade head`.
- **`outbox_pending` / `outbox_dead_letter` > 0**: Inspect `GET /api/ops/outbox?status=dead_letter` (with Bearer token).
- **`worker_healthy == false` / `worker_status == "stale"`**: Heartbeat is older than `WORKER_HEARTBEAT_STALE_SECONDS` (`180s`). On Render Free, the instance may have just woken from sleep.
- **`rate_limiter_backend != "database"` in production**: Verify `DATABASE_URL` points to PostgreSQL and `RATE_LIMITER_BACKEND` is `auto` or `database`.
- **Operations KPIs (`GET /api/metrics`)**: Monitor `tms_operations.ambiguous`, `tms_operations.reconciled_succeeded`, `tms_operations.failed`, and `ESCALATED_OPS` queue volume.

---

## 5. Incident Handling Procedures

### 5.1 TMS `500` Storm ("Upstream timeout")
1. **Expected behavior**: `HttpxTmsClient` retries `GET` calls with exponential backoff. `POST` writes raise `TmsAmbiguousWriteError` and immediately call `GET /v1/shipments/{awb}` before retrying with the same `Idempotency-Key`. If inline retries exhaust during a storm, eval/chat requests escalate cleanly (`ESCALATED_OPS`) and return `OutboxJob` to `pending` with backoff.
2. **Operator action**:
   - Do **not** manually replay writes without checking `GET /api/shipments/{awb}` (`tms_operations` tab in Ops Console).
   - Confirm the worker is alive (`worker_last_heartbeat` advancing) so queued `outbox_jobs` reconcile automatically once TMS recovers.

### 5.2 Dead-Letter Outbox Jobs (`status = 'dead_letter'`)
Jobs move to `dead_letter` after `max_attempts` (`5`) stale/failed attempts.
1. Inspect `outbox_jobs` (`status = 'dead_letter'`) and linked `tms_operations` (`last_error_code`, `last_error_message`, `correlation_id`).
2. Check live shipment state on TMS via `POST /api/shipments/{awb}/sync` (or Ops Console **Sync TMS** button).
3. If TMS already reflects the customer's choice, mark the job resolved or take over the conversation in the Ops Console and update resolution notes. If TMS was temporarily down and the write is still needed, reset `status = 'pending'`, `attempts = 0`, `available_at = NOW()` so the worker executes it safely using the preserved `idempotency_key`.

### 5.3 Stale Worker Lock Reclamation
If an API container or worker crashes mid-job while holding `status = 'processing'`:
- `reclaim_stale_jobs` automatically unlocks jobs where `locked_at < now - WORKER_LOCK_TIMEOUT_SECONDS` (`120s`) on the next worker tick.
- Verify no duplicate execution occurs because `TmsOperationExecutor` checks `tms_operations` and dispatches with the same `Idempotency-Key`.

### 5.4 Credential Exposure / Key Rotation
1. **TMS Key Rotation**: Issue a new `TMS_API_KEY` in the Dellivery TMS portal, update Render API + Worker environment variables, and restart services. Existing encrypted keys in `shipments.tms_key_enc` / `conversations.tms_key_enc` only apply to older records; re-sync or clear stale encrypted keys if revoked.
2. **Gemini / `SECRET_KEY` / `OPS_API_TOKEN` Rotation**: Rotate in Google AI Studio / Render env vars. Note that rotating `SECRET_KEY` invalidates previously Fernet-encrypted `tms_key_enc` blobs; fallback uses `TMS_API_KEY` from env.
3. **Log Hygiene**: Never disable `_pii_scrubber` in `backend/app/core/logging.py`. If PII or a secret is ever spotted in logs, rotate the credential immediately and verify `scrub_secrets_and_phones()` covers the pattern.

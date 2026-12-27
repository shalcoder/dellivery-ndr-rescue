# Dellivery NDR Rescue — Final Audit Baseline

**Audit Date:** 2026-12-27 (IST)  
**Baseline Commit:** `d99b578` (`main`, clean working tree)  
**UI Freeze:** Frontend visual design frozen at `d99b578`.  
**Live Endpoints Inspected:**
- Frontend (Vercel): `https://dellivery-ndr-rescue-snowy-six.vercel.app/`
- Backend API (Render Free, Frankfurt): `https://dellivery-ndr-api-1rh4.onrender.com`
- Database: Supabase PostgreSQL 17.12 (Alembic `0001_initial_schema`)
- TMS Sandbox: `https://d2fx6o52qv8n2b.cloudfront.net`

---

## 1. Baseline Verification Commands & Results

| Command | Result |
|---|---|
| `cd backend && python -m pytest -q` | `50 passed in 13.41s` |
| `cd backend && python -m ruff check app tests alembic` | `All checks passed!` |
| `cd frontend && npx tsc --noEmit && npm run build` | `1607 modules transformed`, built in `6.30s` (0 errors) |
| `GET /api/health` (live Render) | `200 OK` (`database: connected`, `rate_limiter_backend: database`, `llm_provider: gemini`, `outbox_pending: 0`, `worker_last_heartbeat: 2026-12-26T15:18:31.622676+00:00`) |
| `GET /api/metrics` unauthenticated (live Render) | **`200 OK` — CONFIRMED P0 FAIL-OPEN** |
| `GET /api/ops/eval-report` unauthenticated (live Render) | **`200 OK` — CONFIRMED P0 FAIL-OPEN** |
| `GET /api/shipments?state=RESOLVED&page=1&per_page=25` (live Render) | **`200 OK`, `returned=4`, `total=207` — CONFIRMED P1 BUG** |
| `GET /api/shipments?state=RESOLVED&page=2&per_page=25` (live Render) | **`200 OK`, `returned=0`, `total=207` — CONFIRMED P1 BUG** |

---

## 2. Existing Functionality (Verified in Code)

- **Exact competition evaluator routes** (`backend/app/api/eval_routes.py`):
  - `POST /api/eval/conversations` → `{conversation_id, messages: [{text}]}`
  - `POST /api/eval/conversations/{conversation_id}/messages` → `{messages: [{text}]}`
  - Gated by `ENABLE_EVAL_ENDPOINTS` (`404` when `false`).
  - Flushes outbox write-backs synchronously before returning HTTP response.
- **Database schema** (`backend/app/db/models.py`, Alembic `0001_initial_schema`): 11 application tables (`shipments`, `conversations`, `messages`, `tms_operations`, `timeline_events`, `opt_outs`, `audit_logs`, `sync_cursors`, `outbox_jobs`, `rate_limit_buckets`, `rate_limit_entries`) + `alembic_version`.
- **Shared rate limiter** (`backend/app/tms/rate_limiter.py`): `DatabaseSlidingWindowRateLimiter` uses PostgreSQL `SELECT ... FOR UPDATE` on `rate_limit_buckets` and counts `rate_limit_entries` in a 60s sliding window (28 RPM/key).
- **Transactional outbox & worker** (`backend/app/tms/outbox.py`, `backend/app/worker.py`): `SELECT ... FOR UPDATE SKIP LOCKED` on PostgreSQL, stale-lock reclamation, dead-lettering, encrypted runtime key resolution, graceful SIGINT/SIGTERM handling.
- **Conversation engine** (`backend/app/conversations/`): Deterministic-first multilingual NLU (`en`, `hi`, `hinglish`, `ta`) with PII-masked Gemini 2.5 Flash structured-output fallback, strict state machine, IST +3-day / no-Sunday validation, pincode pre-check, max-1 reminder cap, `STOP` opt-out, forbidden-promise backstop, and post-resolution polite handling.
- **7-screen enterprise Ops Console** (`frontend/src/`): Command Center, Shipments, Shipment Detail, Conversation Studio, Analytics & BI, TMS Reliability, Settings (read-only/env-managed).

---

## 3. Confirmed Defects Found

| ID | Severity | File & Line | Defect |
|---|---|---|---|
| **DEF-01** | **P0** | `backend/app/api/ops_routes.py:37-42` | `_verify_ops_auth` **fails open** when `OPS_API_TOKEN` is empty/whitespace. Confirmed live (`GET /api/metrics` and `GET /api/ops/eval-report` return `200` unauthenticated). Uses `!=` instead of `hmac.compare_digest`. |
| **DEF-02** | **P0** | `backend/app/main.py:19-30` | Production startup (`APP_ENV=production`) does **not** reject missing, blank, or weak `OPS_API_TOKEN`. |
| **DEF-03** | **P0** | `frontend/src/api.ts:13-26` | Frontend does not send `Authorization: Bearer <token>` on protected operator API calls. Enforcing fail-closed auth requires a minimal operator token prompt (`sessionStorage` only). |
| **DEF-04** | **P1** | `backend/app/api/ops_routes.py:343-361` | `GET /api/shipments?state=...` filters in Python **after** SQL `LIMIT/OFFSET` and `total` count. Confirmed live (`state=RESOLVED` returns `returned=4, total=207` on page 1 and `0` on page 2). Also has an N+1 query fetching latest conversation per row and lacks `date_from`/`date_to` filters. |
| **DEF-05** | **P1** | `backend/app/tms/client.py:208,290` | `_request_get` and `_request_write` call `resp.json()` without catching `ValueError` (corrupt 200 JSON on write must raise `TmsAmbiguousWriteError`, not unhandled `JSONDecodeError`). `_backoff_delay` ignores HTTP-date `Retry-After` headers. `create_sandbox_ndr` does not catch transport errors cleanly. |
| **DEF-06** | **P1** | `backend/app/tms/outbox.py:30-31` | `_backoff_seconds` is deterministic with no jitter, risking retry bursts under concurrent failures. |
| **DEF-07** | **P1** | `backend/app/conversations/nlu.py` | Missing explicit `human_request` intent (e.g., "talk to a human" / "agent se baat"). `NO_PROMISE_RE` misses bare refund requests ("give me a refund" / "50% refund"). Missing explicit prompt-injection resistance cues. |
| **DEF-08** | **P1** | `backend/app/conversations/orchestrator.py:456-468` | In `_handle_opt_out`, when an eval shipment shares the TMS sandbox placeholder phone hash with an already-opted-out shipment, no AWB-scoped `OptOut` row is written for the new AWB. |
| **DEF-09** | **P1** | `backend/app/core/logging.py:11-28`, `backend/app/core/privacy.py` | Log scrubber `SENSITIVE_KEYS` omits `payment_link`, `payment_url`, `landmark`, `address_landmark`, `customer_name`, `tms_key_enc`, `ops_api_token`, `gemini_api_key`, `llm_api_key`, `database_url`, `secret_key`, `cookie`, `x-api-key`, `x-goog-api-key`. Regex scrubbing does not redact Gemini (`AQ.`, `AIza`), Vercel (`vcp_`), Render (`rnd_`) keys or payment URLs in logs. |
| **DEF-10** | **P2** | `backend/app/main.py:43-49` | CORS uses `allow_methods=["*"]` and `allow_headers=["*"]` instead of explicit allowlists. |
| **DEF-11** | **P2** | `backend/app/worker.py` & `ops_routes.py` | `/api/health` lacks `worker_last_success`, `worker_status`, `worker_healthy` (stale heartbeat detection), and `outbox_failed` / `outbox_dead_letter` counts; no `GET /api/ops/outbox` endpoint to inspect dead-letter/failed jobs. |
| **DEF-12** | **P2** | Repository CI | No `.github/workflows/` CI pipeline exists yet to enforce `ruff`, `pytest`, and frontend `tsc`/`vite build` automatically. |

---

## 4. Production-Only Limitations (Honest Status)

1. **Background worker not deployed on Render Free:** Render returned HTTP `402` (billing required) when creating `starter` services (`dellivery-ndr-api` / `dellivery-ndr-worker`). `dellivery-ndr-api` currently runs on Render Free (cold start ~30–50s); `dellivery-ndr-worker` is defined in `render.yaml` but **not running** on Render. Live `worker_last_heartbeat` (`2026-12-26T15:18:31Z`) is from an earlier local run.
2. **TMS sandbox synthetic phone reuse:** `POST /v1/sandbox/ndr` reuses a hardcoded placeholder phone (`9167021521`) for every synthetic NDR; `is_eval=True` scopes local opt-out suppression to `OptOut.awb` + authoritative TMS `opted_out`, while production (`is_eval=False`) keeps full cross-shipment `phone_hash` suppression.
3. **Optional bonus — Voice recovery:** No telephony provider credentials are configured; voice recovery will **not** be faked.
4. **No live GitHub Actions run yet:** Workflow will be added in this pass; actual remote run status depends on push.

---

## 5. Exact Files Targeted for Remediation

- **Auth, Security & CORS:** `backend/app/core/config.py`, `backend/app/core/security.py`, `backend/app/core/privacy.py`, `backend/app/core/logging.py`, `backend/app/main.py`, `backend/app/api/ops_routes.py`
- **State Filter Pagination & Outbox Ops API:** `backend/app/api/ops_routes.py`
- **Worker & Outbox Reliability:** `backend/app/tms/outbox.py`, `backend/app/worker.py`
- **TMS Client Hardening:** `backend/app/tms/client.py`, `backend/app/tms/operations.py`
- **Conversation & Safety Hardening:** `backend/app/conversations/nlu.py`, `backend/app/conversations/orchestrator.py`, `backend/app/conversations/templates.py`
- **Frontend Operator Auth Gate (minimal, UI frozen):** `frontend/src/api.ts`, `frontend/src/App.tsx` (tiny auth prompt only on `401`, preserving `d99b578` visual design)
- **Tests & CI:** `backend/tests/conftest.py`, new targeted test suites, `.github/workflows/ci.yml`
- **Required Deliverables:** `docs/final_audit_baseline.md`, `docs/worker_operations.md`, `docs/security_assessment.md`, `docs/final_test_report.md`, `docs/evaluator_scorecard.md`, `docs/final_demo_script.md`

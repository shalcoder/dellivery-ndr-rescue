# Dellivery NDR Rescue

Multilingual, AI-assisted failed-delivery recovery platform for Dellivery's COD shipments.

> **Competition build:** India AI Open — Round 2, Forward Deployed Engineer.
> Every item in the feature-status table reflects the verified local implementation state honestly (cloud deployment is left to the operator).

---

## Product Objective

Convert a failed COD delivery attempt (NDR) into a verified customer decision and an idempotent, auditable TMS update:

`NDR event (poll / webhook) → multilingual customer conversation (en / hi / hinglish / ta) → deterministic policy validation → transactional outbox + idempotent TMS write → shipment timeline`

---

## Non-Negotiable Engineering Rules

1. **The LLM proposes; deterministic code validates and executes.** Gemini structured outputs (`LLM_PROVIDER=gemini`) only classify ambiguous turns from PII-masked text. Deterministic Python enforces the state machine, IST `+3` day / no-Sunday rule, pincode serviceability pre-check, confirmation gates, reminder cap (`1`), and all TMS writes.
2. **A retry is not proof that a write failed.** Consequential writes are persisted in `tms_operations` and `outbox_jobs` before network I/O, stamped with a deterministic `Idempotency-Key`, and reconciled via `GET /v1/shipments/{awb}` after `5xx` or timeout failures before retrying.
3. **PII stays out of prompts and logs.** Phone numbers, emails, bearer/`tms_*` keys, and house/flat numbers are masked (`mask_text_for_llm`, `scrub_secrets_and_phones`, `_pii_scrubber`) before Gemini calls or structured logs.
4. **STOP / Opt-out always wins.** Persists `OptOut` locally (`phone_hash`/`awb`), calls `POST /v1/shipments/{awb}/opt-out`, and suppresses all future outreach. Never promises discounts, refunds, or free delivery (`contains_forbidden_promise`).
5. **No fake TMS integrations in production.** Production and staging use `HttpxTmsClient` against the live Dellivery TMS REST API (`https://d2fx6o52qv8n2b.cloudfront.net`).
6. **Honest metric separation.** Operations metrics separate `contacted_count`, `actionable_rescues` (reattempt scheduled, address updated, prepaid pending), `reconciled_writes`, `delivered_count` (`DELIVERED`), and estimated RTO savings (`₹2.95` per actionable rescue vs. `₹10` ceiling on the 300-case benchmark).

---

## Architecture & Documentation

- System Architecture: [ARCHITECTURE.md](ARCHITECTURE.md)
- M1 Discovery Note: [docs/discovery.md](docs/discovery.md)
- Dellivery TMS Contract: [docs/tms-contract.md](docs/tms-contract.md)
- Operations & Deployment Runbook: [docs/runbook.md](docs/runbook.md)
- Architecture Decision Records:
  - [ADR 001 — Deterministic State Machine + Gemini Structured Outputs](docs/decisions/001-deterministic-state-machine-with-gemini-structured-outputs.md)
  - [ADR 002 — Transactional Outbox + Idempotent TMS Reconciliation](docs/decisions/002-transactional-outbox-and-idempotent-tms-reconciliation.md)
  - [ADR 003 — PostgreSQL-Backed Shared Rate Limiter](docs/decisions/003-postgresql-backed-shared-rate-limiter.md)
- AI Disclosure: [AI_USAGE.md](AI_USAGE.md)
- 300-Case Offline Benchmark Report: [docs/eval_report.json](docs/eval_report.json)

---

## Finalized Technology Stack & Deployment Targets

| Layer | Technology | Target |
|---|---|---|
| **Frontend** | React 19, TypeScript, Vite 6, Tailwind CSS v4, `shadcn/ui` | Vercel |
| **Backend API** | Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.0, `httpx` | Render Starter (Web) |
| **Background Worker** | Persistent worker (`python -m app.worker`) + Transactional Outbox (`outbox_jobs`) | Render Starter (Worker) |
| **Database & Migrations** | PostgreSQL 16+ (`psycopg[binary]`) + Alembic (SQLite supported locally) | Supabase Pro |
| **Shared Rate Limiter** | PostgreSQL-backed sliding window (`rate_limit_buckets`, `rate_limit_entries`, 28 RPM/key) | Supabase Pro |
| **AI / NLU** | Gemini API structured outputs (PII-masked) + deterministic NLU fallback | Google Gemini API |

---

## Competition Evaluation Endpoints

Controlled by `ENABLE_EVAL_ENDPOINTS=true` (`404` when `false`). Both endpoints flush TMS write-backs synchronously before returning:

- `POST /api/eval/conversations`
  - Request: `{"awb": "<awb>", "tms_api_key": "<key>"}`
  - Response: `{"conversation_id": "<id>", "messages": [{"text": "..."}]}`
- `POST /api/eval/conversations/{id}/messages`
  - Request: `{"text": "<customer_message>"}`
  - Response: `{"messages": [{"text": "..."}]}`

---

## Local Development

Requirements: Python 3.12+, Node.js 20+, npm, and PostgreSQL 16+ (or SQLite for local dev).

1. Copy `.env.example` to `.env` and set local values (never commit `.env`).
2. Start backend API (Terminal 1):
   ```bash
   cd backend
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1
   # macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   python -m alembic upgrade head
   uvicorn app.main:app --reload --port 8000
   ```
3. Start persistent background worker (Terminal 2):
   ```bash
   cd backend
   python -m app.worker
   ```
4. Start frontend dev server (Terminal 3):
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
5. Check `http://localhost:8000/api/health` and `http://localhost:5173`. Local API docs are at `http://localhost:8000/docs` (`APP_ENV != production`).

---

## Verification Commands

```bash
# Backend migrations, lint, tests, and 300-case evaluation harness (from backend/)
python -m alembic upgrade head
python -m ruff check app tests
python -m pytest -v
python -m app.eval_harness.runner

# Frontend production build (from frontend/)
npm install && npm run build
```

---

## Feature Status

| Area | Status | Notes |
|---|---|---|
| Architecture, Discovery, TMS Contract, Runbook, ADRs, AI Usage | **Implemented & verified locally** | Grounded in pilot pack, verified TMS contract, and finalized stack (`ARCHITECTURE.md`, `docs/`) |
| Core FastAPI app, Privacy/Dates/Security, TMS client & reconciliation | **Implemented & verified locally** | `backend/app/core/`, `backend/app/tms/`, `backend/app/api/` verified via `pytest` and `ruff` |
| Deterministic Conversation Orchestrator & 300-case Eval Harness | **Implemented & verified locally** | `docs/eval_report.json` records `300/300` (`100.0%`), `0` false promises, `0` PII leaks |
| Competition Eval Endpoints (`POST /api/eval/conversations*`) | **Implemented & verified locally** | Synchronous outbox flush before returning; exact request/response schemas preserved |
| Alembic Migrations, Outbox, Persistent Worker, PG Rate Limiter | **Implemented & verified locally** | `0001_initial_schema.py` (11 tables), `outbox.py`, `worker.py`, `DatabaseSlidingWindowRateLimiter` |
| Gemini Structured Outputs Integration | **Implemented & verified locally** | PII-masked `generateContent` JSON `responseSchema` with deterministic validation & fallback (`nlu.py`) |
| Frontend `shadcn/ui` Integration & Build | **Implemented & verified locally** | React 19 + TypeScript + Vite 6 + Tailwind v4 + `shadcn/ui` (`OpsConsole`, `CustomerChat`), `npm run build` passes |
| Render / Vercel / Docker Deployment Manifests | **Implemented & verified locally (cloud deployment left to operator)** | `render.yaml`, `vercel.json`, `backend/Dockerfile`, `backend/start-api.sh`, `backend/start-worker.sh`, `.env.example` |

---

## Security & Pilot Dataset Handling

- Keep raw pilot pack files (`ndr_events.jsonl`, `sample_conversations.jsonl`, `data/private/`) untracked locally; never commit `.env`, API keys, bearer tokens, or customer PII.
- Store secrets exclusively in environment variables. Rotate any credential immediately if exposed.
- No shared demo passwords are committed; set `OPS_API_TOKEN` in production to protect ops endpoints.

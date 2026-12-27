# Dellivery NDR Rescue

Multilingual failed-delivery recovery platform for Dellivery's COD shipments. Built for **India AI Open — Round 2 (Forward Deployed Engineer)**.

- **Live Ops Console:** https://dellivery-ndr-rescue-snowy-six.vercel.app/
- **Live Backend API:** https://dellivery-ndr-api-1rh4.onrender.com
- **API Health:** https://dellivery-ndr-api-1rh4.onrender.com/api/health

> **Judge access:** Open the live Ops Console and click **Unlock Console**. A time-bounded demo token (`JUDGE_OPS_TOKEN`, valid until **31 Jan 2027**) is pre-filled in the prompt; your primary `OPS_API_TOKEN` stays server-side only. The two `/api/eval/conversations` endpoints authenticate against the TMS using the caller's `tms_api_key` and do not need an ops token.

---

## What it does

```
NDR event (poll / webhook)
  → multilingual chat (English, Hinglish, Hindi, Tamil)
  → deterministic policy checks (dates, no Sundays, pincodes, confirmation)
  → transactional outbox + idempotent TMS write-back
  → shipment timeline + ops console
```

The model doesn't execute TMS writes or invent promises. Gemini structured outputs (`gemini-2.5-flash`) only run as a fallback when deterministic parsing isn't confident enough, and customer phones and flat/house numbers are masked before the prompt goes out.

---

## Key guarantees

- **Reconcile before retry.** Every mutating TMS request writes to `tms_operations` and `outbox_jobs` before calling HTTP, sends a deterministic `Idempotency-Key`, and checks `GET /v1/shipments/{awb}` after a timeout, `5xx`, or malformed `200` JSON before deciding whether to retry.
- **Shared rate limiting.** Outbound TMS calls are capped at **28 RPM/key** (headroom under the TMS limit of 30 RPM) via a PostgreSQL sliding-window limiter (`rate_limit_buckets`, `rate_limit_entries`).
- **Deterministic guardrails.** IST `+3` day window, no Sundays, live pincode serviceability lookup before address updates, explicit confirmation before writes, max **1** reminder per conversation, and no refund/discount/free-delivery promises.
- **Consent and privacy.** `STOP` persists locally (`opt_outs`) and on the TMS, blocking future replies and reminders. Production suppresses across AWBs sharing a phone hash; eval runs scope local opt-out to the AWB so the sandbox's shared placeholder phone doesn't collide across tests. Logs redact phones, tokens, API keys, addresses, and payment URLs.
- **Honest metrics.** Contacted counts, actionable rescues (reattempt scheduled, address updated, prepaid link issued), and confirmed deliveries (`TMS status = DELIVERED`) are tracked separately. Savings numbers are labeled as estimates based on configured assumptions (`₹1.80/contact`, `₹175` avg RTO, `72%` delivery rate).

---

## Stack & deployment

| Layer | Tech | Where it runs |
|---|---|---|
| Frontend | React 19, TypeScript, Vite 6, Tailwind v4, `shadcn/ui` | Vercel |
| Backend API | Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.0, `httpx` | Render Free (with `ENABLE_EMBEDDED_WORKER=true`) |
| Background worker | `python -m app.worker` (`SELECT ... FOR UPDATE SKIP LOCKED` outbox + 60s NDR poll) | Embedded in API on Free tier; separate Starter worker defined in `render.yaml` |
| Database | PostgreSQL 17 + Alembic (`0001_initial_schema`, `0002_brand_policies` — 12 app tables) | Supabase |
| NLU | Deterministic parser + Gemini `2.5-flash` structured-output fallback | Google Gemini API |

*Hosting note:* Render Free sleeps after ~15 minutes of inactivity, so the embedded worker polls continuously while awake. Switching to `ENABLE_EMBEDDED_WORKER=false` + deploying the dedicated `dellivery-ndr-worker` service on Render Starter requires zero code changes.

---

## Evaluation endpoints

Controlled by `ENABLE_EVAL_ENDPOINTS=true` (`404` when `false`). Both flush outbox writes synchronously before responding.

- `POST /api/eval/conversations`
  - Request: `{"awb": "SHIPMENT_AWB", "tms_api_key": "TMS_SANDBOX_KEY"}`
  - Response: `{"conversation_id": "conv_123", "messages": [{"text": "..."}]}`
- `POST /api/eval/conversations/{id}/messages`
  - Request: `{"text": "Please deliver tomorrow evening"}`
  - Response: `{"messages": [{"text": "..."}]}`

---

## Ops console screens

1. **Command Center** — live KPIs, attempt date trend, funnel, reason breakdown, exception queue.
2. **Shipments** — search, reason/brand/state/outcome/date filters, SQL window-function pagination (exact totals across multi-conversation AWBs).
3. **Shipment Detail** — masked customer info, recovery status, conversation log, TMS operation ledger (`Idempotency-Key`, attempts, correlation ID), timeline.
4. **Conversation Studio** — WhatsApp-style chat with Hindi/Tamil script rendering, quick actions, human takeover/release, operator replies, and `STOP` suppression.
5. **Analytics & BI** — live conversion funnel, brand volume, modeled unit economics, and the bundled 300-case offline benchmark report.
6. **TMS Reliability** — live DB, rate limiter, outbox counts, worker heartbeat/status, idempotency ledger, and copyable eval `curl` snippets.
7. **Settings & Policies** — global read-only guardrails, env-managed integration status, and editable PostgreSQL-backed **Per-Brand Recovery Policies** (default language, allowed slots, reminder toggle capped at 1).

Keyboard shortcuts: `1`–`6` switch screens, `R` refreshes telemetry, `Esc` closes drawers/modals.

---

## Docs

- [docs/discovery.md](docs/discovery.md) — M1 discovery note (2-page limit, explicit V1 scope/non-scope & risk register)
- [ARCHITECTURE.md](ARCHITECTURE.md) — system design, schema, flows, trade-offs
- [docs/tms-contract.md](docs/tms-contract.md) — Dellivery TMS sandbox endpoints & error codes
- [docs/runbook.md](docs/runbook.md) — local setup, env vars, deployment, incident handling
- [docs/eval_report.json](docs/eval_report.json) — 300-case offline evaluation output
- [AI_USAGE.md](AI_USAGE.md) — runtime AI and AI-assisted development disclosure
- [docs/decisions/](docs/decisions/) — 3 short ADRs

---

## Local setup

Requires Python 3.12+ and Node.js 20+.

```bash
# 1. Env
cp .env.example .env

# 2. Backend (Terminal 1)
cd backend
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1 | macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m alembic upgrade head
uvicorn app.main:app --reload --port 8000

# 3. Worker (Terminal 2, optional if ENABLE_EMBEDDED_WORKER=true)
cd backend
python -m app.worker

# 4. Frontend (Terminal 3)
cd frontend
npm install
npm run dev
```

Local OpenAPI docs: `http://localhost:8000/docs` (disabled when `APP_ENV=production`).

---

## Tests & current results

```bash
cd backend
python -m ruff check app tests alembic
python -m pytest -v
python -m app.eval_harness.runner   # runs 300-case offline harness against FakeTmsClient

cd ../frontend
npx tsc --noEmit && npm run build
```

Latest verified results:
- **Backend tests:** `64 passed` (`pytest`) covering auth fail-closed matrix, expiring judge token, SQL window-function pagination, per-brand policies, TMS fault injection, dropped-response reconciliation, outbox/worker recovery, adversarial NLU cases, and PII scrubbing.
- **Lint & build:** `ruff` clean, `tsc --noEmit` clean, Vite production build clean (`1609` modules).
- **Offline benchmark ([docs/eval_report.json](docs/eval_report.json)):** `300/300` (`en 94/94`, `hinglish 88/88`, `hi 69/69`, `ta 49/49`), `0` false promises, `0` PII phone leaks, modeled `₹2.95` per actionable rescue (this is an offline benchmark with a simulated TMS, not a live delivery-success rate).
- **GitHub Actions CI:** `.github/workflows/ci.yml` runs backend lint/tests and frontend typecheck/build on `main`.

---

## What's not built

- **Outbound voice recovery:** No telephony provider credentials (Twilio/Exotel) are configured, so no mock dialer was added.

---

## Secrets & pilot data

Raw pilot pack files (`ndr_events.jsonl`, `sample_conversations.jsonl`, `data/private/`) and `.env` files are gitignored and stay local. Never commit API keys, bearer tokens, or real customer PII.

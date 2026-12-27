# System Architecture — Dellivery NDR Rescue

## 1. Architectural Overview & Design Principles

Dellivery NDR Rescue converts failed cash-on-delivery (COD) first-attempt deliveries (Non-Delivery Reports, NDRs) into verified customer decisions and safe, auditable Transportation Management System (TMS) updates:

```text
NDR Event (TMS Poll / Webhook)
   │
   ▼
Customer Conversation (WhatsApp-style Web / Eval API; en, hi, hinglish, ta)
   │
   ▼
Deterministic-First NLU + PII-Masked Gemini Structured Output Fallback
   │
   ▼
Deterministic State Machine & Policy Validator (IST +3d no Sunday, Pincode pre-check, STOP, No-Promise)
   │
   ▼
Transactional Outbox (`outbox_jobs`) + Idempotent Operation Ledger (`tms_operations`)
   │                                            │
   ├─ Inline Sync Flush (Eval & Interactive) ───┤
   └─ Persistent Worker (`python -m app.worker`)┴─► Shared PG Sliding-Window Rate Limiter (28 RPM/key)
                                                         │
                                                         ▼
                                               Dellivery TMS REST API (`Idempotency-Key` + GET Reconciliation)
```

### Non-Negotiable Architectural Rules
1. **Deterministic control over probabilistic NLU**: An LLM (Gemini structured outputs) only classifies intent and extracts structured slots/fields from PII-masked text when deterministic NLU is uncertain. Application code owns all state transitions, business rule validation, and TMS writes.
2. **A retry is never proof that a write failed**: Every mutating TMS write is persisted in `tms_operations` and `outbox_jobs` before network I/O, stamped with a deterministic `Idempotency-Key`, and reconciled via `GET /v1/shipments/{awb}` after any `5xx` or transport timeout before any retry occurs.
3. **Zero raw PII at AI and log boundaries**: Phone numbers, emails, bearer/TMS tokens, and house/flat numbers are masked (`mask_text_for_llm`, `scrub_secrets_and_phones`, `redact_for_storage_log`) before entering Gemini prompts or structured logs.
4. **STOP / Opt-Out always wins**: Customer `STOP` immediately persists `OptOut` (by `phone_hash` and `awb`), executes `POST /v1/shipments/{awb}/opt-out`, transitions the conversation to `OPTED_OUT`, and suppresses all future outreach and automated replies.
5. **No fake TMS integrations in production**: Production and staging paths call the real Dellivery TMS REST API (`https://d2fx6o52qv8n2b.cloudfront.net`) through `HttpxTmsClient`. Offline mocks are restricted strictly to unit tests and the offline evaluation harness (`backend/app/eval_harness/runner.py`).

---

## 2. Finalized Technology Stack & Deployment Topology

| Layer | Technology | Hosting Target | Responsibility |
|---|---|---|---|
| **Frontend** | React 19 + TypeScript 5.7 + Vite 6 + Tailwind CSS v4 + `shadcn/ui` | **Vercel** | Operations Console (KPIs, shipment queue, takeover/release, TMS ledger, timeline) and WhatsApp-style Customer Chat |
| **Backend API** | Python 3.12+ + FastAPI + Pydantic v2 + SQLAlchemy 2.0 + `httpx` | **Render Starter** (Web Service) | Competition evaluation routes, Operations Console API, Customer Chat API, TMS webhook receiver, health diagnostics |
| **Background Worker** | Python 3.12+ (`python -m app.worker`) + Transactional Outbox | **Render Starter Worker** | Drains `outbox_jobs`, reclaims stale worker locks, retries ambiguous TMS writes with reconciliation, polls open NDRs periodically |
| **Database & Migrations** | PostgreSQL 16+ (`psycopg[binary]`) + Alembic | **Supabase Pro** | Source of truth for shipments, conversations, messages, `tms_operations`, `outbox_jobs`, `rate_limit_*`, `opt_outs`, `audit_logs` |
| **AI / NLU** | Gemini API (`generateContent` REST with JSON `responseSchema`) + deterministic NLU | **Google Gemini API** | Optional fallback when deterministic confidence `< 0.7` / `unclear`, operating strictly on PII-masked text |
| **Shared Rate Limiter** | PostgreSQL-backed sliding window (`rate_limit_buckets` + `rate_limit_entries`) | **Supabase Pro** | Coordinates `TMS_RATE_LIMIT_RPM` (default `28` RPM) per hashed API key across API and Worker processes |

*(Local development, Pytest unit tests, and the 300-case offline evaluation harness also support SQLite with WAL mode via `backend/app/db/session.py`.)*

---

## 3. Repository & Module Map

```text
dellivery-ndr-rescue/
├── ARCHITECTURE.md                  # System architecture (this document)
├── AI_USAGE.md                      # Runtime AI & engineering disclosure
├── README.md                        # Project overview, setup, status, verification
├── render.yaml                      # Render Starter API + Worker deployment manifest
├── vercel.json                      # Vercel SPA build & routing manifest
├── .env.example                     # Environment variable contract (no secrets)
├── docs/
│   ├── discovery.md                 # M1 discovery note & pilot pack aggregate insights
│   ├── tms-contract.md              # Verified Dellivery TMS sandbox API contract
│   ├── runbook.md                   # Dev, migration, deployment, monitoring & incidents
│   ├── eval_report.json             # 300-case offline benchmark report
│   └── decisions/
│       ├── 001-deterministic-state-machine-with-gemini-structured-outputs.md
│       ├── 002-transactional-outbox-and-idempotent-tms-reconciliation.md
│       └── 003-postgresql-backed-shared-rate-limiter.md
├── backend/
│   ├── Dockerfile                   # Python 3.12-slim container for API & Worker
│   ├── start-api.sh                 # Runs `alembic upgrade head` + `uvicorn app.main:app`
│   ├── start-worker.sh              # Runs `python -m app.worker`
│   ├── alembic.ini                  # Alembic configuration (`prepend_sys_path = .`)
│   ├── alembic/                     # Migration environment & versioned revisions
│   ├── requirements.txt / pyproject.toml
│   ├── app/
│   │   ├── main.py                  # FastAPI lifespan, CORS, router registration
│   │   ├── worker.py                # Persistent worker loop, lock reclamation, NDR poller
│   │   ├── core/
│   │   │   ├── config.py            # Pydantic Settings (`LLM_PROVIDER`, worker, rate limiter)
│   │   │   ├── dates.py             # IST timezone, +3 day window, no-Sunday validator
│   │   │   ├── logging.py           # structlog JSON logging with automatic PII/secret scrubber
│   │   │   ├── privacy.py           # PII masking, hashing, forbidden-promise detector
│   │   │   └── security.py          # Fernet encryption for TMS keys, SHA-256 key prefixing
│   │   ├── db/
│   │   │   ├── models.py            # SQLAlchemy 2.0 ORM (12 tables incl. brand_policies)
│   │   │   └── session.py           # Engine normalization (`psycopg`), WAL SQLite pragmas
│   │   ├── tms/
│   │   │   ├── schemas.py           # TMS Pydantic DTOs, reason normalization, error types
│   │   │   ├── rate_limiter.py      # `RateLimiterProtocol`, PG + in-memory sliding window
│   │   │   ├── client.py            # `TmsClientProtocol`, `HttpxTmsClient`
│   │   │   ├── operations.py        # `TmsOperationExecutor`, reconciliation, `poll_open_ndrs`
│   │   │   └── outbox.py            # Transactional outbox enqueue, inline flush, worker claim
│   │   ├── conversations/
│   │   │   ├── state_machine.py     # 13 states + `ALLOWED_TRANSITIONS` + `assert_transition`
│   │   │   ├── nlu.py               # Multilingual deterministic NLU + Gemini structured fallback
│   │   │   ├── templates.py         # `en`, `hi`, `hinglish`, `ta` response templates
│   │   │   └── orchestrator.py      # `ConversationOrchestrator` + inline outbox flush
│   │   ├── api/
│   │   │   ├── schemas.py           # Request/response contracts (eval + ops)
│   │   │   ├── eval_routes.py       # Competition eval routes (`POST /api/eval/...`)
│   │   │   └── ops_routes.py        # Health, metrics, shipments, chat, takeover, webhooks
│   │   └── eval_harness/
│   │       └── runner.py            # 300-case deterministic offline evaluator
│   └── tests/                       # Pytest suite
└── frontend/
    ├── package.json / package-lock.json
    ├── components.json / tsconfig.json / vite.config.ts
    └── src/
        ├── App.tsx                  # Header, health indicator, Ops/Chat navigation
        ├── api.ts                   # Typed fetch client for backend API
        ├── types.ts                 # Shared TypeScript interfaces
        ├── lib/utils.ts             # `cn` class merger
        └── components/
            ├── ui/                  # `shadcn/ui` primitives (button, badge, card, input, tabs, table)
            ├── CommandCenterView.tsx # Live KPIs, trend, funnel, reason breakdown, exception queue
            ├── ShipmentsView.tsx     # Search, multi-filter, SQL window-function pagination
            ├── ShipmentDetailView.tsx # Masked PII, conversation, TMS ledger, timeline
            ├── AnalyticsView.tsx     # Funnel, brand volume, unit economics, 300-case eval report
            ├── SystemHealthView.tsx  # DB, rate limiter, outbox, worker heartbeat, eval curl
            ├── SettingsView.tsx      # Global guardrails & editable per-brand policies
            ├── AppLoader.tsx         # Branded boot loader (exits on /api/health or 950ms)
            └── CustomerChat.tsx     # WhatsApp-style chat simulator, slot/address drawers, sandbox seed
```

---

## 4. Data Model (11 Tables, Managed via Alembic)

All schema changes are managed in `backend/alembic/versions/` against `Base.metadata` in `backend/app/db/models.py`:

| Table | Purpose | Key Columns & Constraints |
|---|---|---|
| `shipments` | Local projection of NDR shipment state | `awb` (unique), `ndr_id`, `brand`, `reason_code`, `payment_mode`, `cod_amount`, `customer_phone_masked`, `customer_phone_hash`, `address_*`, `tms_status`, `next_attempt_*`, `payment_link`, `opted_out`, `human_takeover`, `outcome`, `tms_key_hash`, `tms_key_enc` |
| `conversations` | Active & resolved recovery sessions | `id` (`conv_*` PK), `awb` (FK `shipments.awb`), `channel`, `language`, `state`, `reason_code`, `pending_action_json`, `collected_data_json`, `reminder_count`, `human_takeover`, `takeover_by`, `opted_out`, `outcome`, `is_eval`, `tms_key_enc` |
| `messages` | Full turn history with redacted log copy | `id` PK, `conversation_id` (FK), `role` (`agent`/`customer`/`human_ops`/`system`), `text`, `redacted_text`, `metadata_json` |
| `tms_operations` | Idempotent TMS write ledger | `id` PK, `idempotency_key` (unique), `conversation_id` (FK), `awb`, `action_type`, `endpoint_path`, `payload_json`, `status` (`pending`/`in_flight`/`succeeded`/`ambiguous`/`reconciled_succeeded`/`reconciled_not_applied`/`failed`), `attempts`, `last_http_status`, `last_error_code`, `response_json`, `correlation_id` |
| `timeline_events` | Unified audit timeline (TMS + agent + ops) | `id` PK, `awb` (FK), `conversation_id`, `source`, `event_type`, `detail`, `occurred_at`; `uq_timeline_dedupe` unique constraint |
| `opt_outs` | Persistent STOP suppression list | `id` PK, `phone_hash` (unique), `awb`, `reason`, `created_at` |
| `audit_logs` | Structured security & orchestration audit trail | `id` PK, `correlation_id`, `actor`, `event`, `resource_type`, `resource_id`, `metadata_json` |
| `sync_cursors` | Pagination & worker liveness cursors | `key` PK (`ndr_open_page`, `worker_heartbeat`), `value`, `updated_at` |
| `outbox_jobs` | Transactional outbox for consequential TMS writes | `id` PK, `job_type` (`"tms_write"`), `dedupe_key` (unique), `awb`, `conversation_id` (FK), `tms_operation_id` (FK), `payload_json`, `status` (`pending`/`processing`/`completed`/`failed`/`dead_letter`), `attempts`, `max_attempts`, `available_at`, `locked_at`, `locked_by`, `last_error`, `correlation_id`, `completed_at`; index `ix_outbox_status_available` |
| `rate_limit_buckets` | Per-API-key serialization anchor | `key_id` PK (16-char SHA-256 prefix, never plaintext key), `updated_at` |
| `rate_limit_entries` | Sliding-window request timestamps | `id` PK, `key_id` (FK `rate_limit_buckets.key_id` cascade), `acquired_at`; index `ix_rate_limit_key_acquired` |

---

## 5. Conversation State Machine & Guardrails

Defined in `backend/app/conversations/state_machine.py`:

- **States (13 total)**:
  - **Active**: `GREETING`, `AWAITING_RESPONSE`, `AWAITING_ADDRESS_DETAILS`, `AWAITING_PINCODE_CORRECTION`, `AWAITING_SLOT`, `AWAITING_CONFIRMATION`, `REMINDER_SENT`, `EXECUTING_TMS`, `ESCALATED_OPS`, `HUMAN_TAKEOVER`
  - **Terminal**: `RESOLVED`, `OPTED_OUT`, `CLOSED_POLITELY`
- Every transition passes through `assert_transition(current, target)` backed by `ALLOWED_TRANSITIONS` (raising `InvalidStateTransitionError` on illegal jumps).

```text
  GREETING ──► AWAITING_RESPONSE ◄──► AWAITING_SLOT / AWAITING_ADDRESS_DETAILS / AWAITING_PINCODE_CORRECTION
                      │                                       │
                      ▼                                       ▼
               REMINDER_SENT (max 1)                 AWAITING_CONFIRMATION
                      │ (2nd attempt)                         │ ("yes" / confirm)
                      ▼                                       ▼
                ESCALATED_OPS ◄────(ambiguous/4xx)──── EXECUTING_TMS ──► RESOLVED
                      ▲                                       │
                      └───────────(worker recovery)───────────┘

  Any state ──(STOP intent / TMS 409 OPTED_OUT)──► OPTED_OUT (terminal, outreach suppressed)
  Active    ──(abuse intent)─────────────────────► CLOSED_POLITELY (terminal)
  Any state ──(ops takeover)─────────────────────► HUMAN_TAKEOVER ──(ops release)──► AWAITING_RESPONSE
```

### Mandatory Business Rules Enforced in `ConversationOrchestrator` & `core/`
- **Reattempt Window (`core/dates.py`)**: `today` through `today + 3` days in `Asia/Kolkata` (IST). Sundays (`weekday == 6`) are rejected both locally and by TMS (`422 SUNDAY`); valid alternatives are presented. Valid slots: `morning`, `afternoon`, `evening`.
- **Address Update**: Requires `line1` (house/flat + street), `landmark`, and 6-digit `pincode`. Pincode is validated via `GET /v1/pincodes/{pincode}` before confirming or writing to TMS; non-numeric or unserviceable pincodes transition to `AWAITING_PINCODE_CORRECTION`.
- **COD-to-Prepaid**: Confirms customer intent, calls `POST /v1/shipments/{awb}/payment-mode` (`{"mode":"prepaid"}`), and returns only the official TMS-issued `payment_link`.
- **RTO / Never Ordered**: Confirms intent, then calls `POST /v1/shipments/{awb}/rto` with reason (`not_ordered` or `customer_refused`).
- **STOP / Opt-Out**: Always overrides any pending action or state; inserts `OptOut`, dispatches `opt_out` via outbox, and returns empty `messages: []` on any subsequent turn or conversation start for that `awb` or `phone_hash`.
- **No False Promises (`contains_forbidden_promise`)**: Blocks refund, discount, cashback, or free-delivery commitments both on customer input (`NO_PROMISE_RE`) and as a hard outbound regex guard on every `agent` message before persistence.
- **Reminder Cap**: `send_reminder()` allows strictly `1` reminder (`reminder_count == 1`); a second trigger escalates immediately to `ESCALATED_OPS` (`no_reply_escalated`).

---

## 6. NLU & Gemini Structured Output Boundary

`backend/app/conversations/nlu.py` implements a **deterministic-first, PII-masked LLM fallback** pipeline:

1. **Deterministic Stage (`parse_customer_turn_deterministic`)**:
   - Detects script/language (`ta` Tamil, `hi` Devanagari, `hinglish` Romanized Hindi cues, `en` English).
   - Evaluates safety rules first (`opt_out` > `close_politely` > `no_promise`), then state-contextual confirms/denies/pincodes, then `prepaid`, `rto`, `address_update`, `landmark_only`, `redirect` (off-topic such as cricket/weather evaluated before date words), and `reattempt` (`today`/`aaj`, `tomorrow`/`kal`, `day after tomorrow`/`parso`, `in 3 days`, ISO dates, slots).
2. **Gemini Structured Output Fallback (`_try_llm_parse`)**:
   - Invoked **only** when deterministic `intent == "unclear"` (or `confidence < 0.7`) AND `LLM_PROVIDER == "gemini"` AND `effective_llm_api_key` is set.
   - Input text is scrubbed via `mask_text_for_llm(text)` (replacing phone numbers, emails, bearer/TMS keys, and flat/house numbers with `[NUM]`/`[REDACTED_*]`).
   - Calls `POST {GEMINI_BASE_URL}/models/{LLM_MODEL}:generateContent` (`x-goog-api-key` header) with `temperature: 0`, `responseMimeType: "application/json"`, and an OpenAPI-3.0-subset `responseSchema` (uppercase types, `nullable: true`, `enum`, `required`).
   - Validates JSON against `ParsedTurn` (`source="llm"`). If `intent == "address_update"`, local `_extract_address_parts(text)` always fills/replaces any masked `[NUM]` placeholders before returning so real house numbers reach TMS while never leaving the server in LLM prompts.
   - Any timeout, HTTP failure, or invalid JSON silently falls back to the deterministic `ParsedTurn`.

---

## 7. Transactional Outbox, Idempotency & Persistent Worker

### 7.1 Dual-Mode Execution: Inline Eval Flush + Persistent Worker Recovery
- **Atomic Enqueue**: When a customer confirms a consequential action (or sends `STOP`), `enqueue_tms_write_job` inserts/reuses the `TmsOperation` row (`idempotency_key = dlv-{action}-{sha256[:28]}`) and the `OutboxJob` row (`dedupe_key = tms_write:{idempotency_key}`) inside the same SQL transaction as state updates.
- **Synchronous Flush for Eval & Chat (`claim_for_inline=True`)**:
  - Competition evaluation endpoints (`POST /api/eval/conversations`, `POST /api/eval/conversations/{id}/messages`) and interactive chat require the TMS write-back to be completed before the HTTP response returns.
  - `claim_for_inline=True` inserts/claims the `OutboxJob` already in `status="processing"` with `locked_by="inline:{correlation_id}"` before committing, preventing the background worker from racing the inline request.
  - `flush_outbox_job` executes `TmsOperationExecutor.execute(...)`:
    - On `200`: marks `TmsOperation` `succeeded` and `OutboxJob` `completed`.
    - On definitive `4xx` (`SUNDAY`, `NOT_SERVICEABLE`, `OPTED_OUT`): marks `TmsOperation` & `OutboxJob` `failed` and transitions the conversation appropriately.
    - On `TmsAmbiguousWriteError` (`5xx` or timeout even after inline `GET` reconciliation): transitions the conversation to `ESCALATED_OPS` so the HTTP endpoint returns promptly, while resetting `OutboxJob` to `pending` with exponential backoff (`available_at`) so the persistent worker continues background reconciliation and retry!
- **Persistent Worker (`backend/app/worker.py`)**:
  - Started via `python -m app.worker`.
  - Waits for database/schema readiness on startup so it never crash-loops during migrations.
  - Each tick (`WORKER_POLL_INTERVAL_SECONDS=2.0`):
    1. `reclaim_stale_jobs` recovers `processing` jobs whose `locked_at` exceeded `WORKER_LOCK_TIMEOUT_SECONDS` (120s), moving them to `pending` or `dead_letter` once `attempts >= max_attempts`.
    2. `claim_next_outbox_job` claims pending jobs (`FOR UPDATE SKIP LOCKED` on PostgreSQL; atomic conditional `UPDATE` on SQLite) and commits the claim before async HTTP I/O.
    3. Executes `TmsOperationExecutor.execute`; on success, updates `Conversation` (only from `EXECUTING_TMS` or `ESCALATED_OPS`, preserving `OPTED_OUT`/`HUMAN_TAKEOVER`) and `Shipment` to `RESOLVED` and logs `WORKER_OUTBOX_COMPLETED`.
    4. Runs periodic `poll_open_ndrs` every `WORKER_NDR_POLL_INTERVAL_SECONDS` (60s) when `TMS_API_KEY` is configured.
    5. Upserts `sync_cursors["worker_heartbeat"]` with the current UTC timestamp for `/api/health`.

### 7.2 Shared PostgreSQL Sliding-Window Rate Limiter
- The TMS enforces **30 requests/minute per API key**; the platform caps outbound calls at **28 RPM** (`TMS_RATE_LIMIT_RPM=28`) to leave safety headroom.
- `DatabaseSlidingWindowRateLimiter` coordinates API and Worker processes via Supabase Pro PostgreSQL:
  - Upserts `rate_limit_buckets(key_id)` using the 16-char SHA-256 key prefix.
  - Acquires a per-key row lock (`SELECT ... FOR UPDATE` on PostgreSQL; `BEGIN IMMEDIATE` + lock retry on SQLite) inside `asyncio.to_thread(...)`.
  - Purges entries older than `60s`, counts active timestamps, and either inserts a new `RateLimitEntry` or releases the lock and awaits the earliest expiry before retrying.
  - `RATE_LIMITER_BACKEND=auto` selects `DatabaseSlidingWindowRateLimiter` for PostgreSQL / persistent DBs and falls back cleanly to in-memory `KeyedSlidingWindowRateLimiter` for uninitialized or `:memory:` SQLite unit tests.

---

## 8. HTTP API Surface

### Competition Evaluation Endpoints (Preserved Exactly)
- `POST /api/eval/conversations`
  - Request: `{"awb": "<awb>", "tms_api_key": "<key>"}`
  - Response: `{"conversation_id": "<id>", "messages": [{"text": "..."}]}`
  - Gated by `ENABLE_EVAL_ENDPOINTS=true` (`404` when `false`). Completes TMS read & state persistence before returning.
- `POST /api/eval/conversations/{conversation_id}/messages`
  - Request: `{"text": "<customer_message>"}`
  - Response: `{"messages": [{"text": "..."}]}`
  - Completes NLU, validation, and synchronous outbox TMS write-back before returning.

### Operations, Chat, Webhook & Health Endpoints
- `GET /api/health`: Returns `status` (`ok`/`degraded`), `database`, `environment`, `eval_endpoints_enabled`, `llm_provider`, `tms_rate_limit_rpm`, `today_ist`, `rate_limiter_backend`, `outbox_pending`, and `worker_last_heartbeat` (gracefully returning `degraded` HTTP 200 if DB is unreachable/unmigrated).
- `GET /api/meta/dates`: Valid IST reattempt dates (excluding Sundays) and slots.
- `GET /api/metrics`: Separated operational & financial metrics (`contacted_count`, `actionable_rescues`, `delivered_count`, `reconciled_writes`, `median_time_to_resolve_min`, unit economics).
- `GET /api/shipments`, `GET /api/shipments/{awb}`, `POST /api/shipments/{awb}/sync`
- `POST /api/tms/poll`, `POST /api/sandbox/seed`, `GET /api/pincodes/{pincode}`
- `POST /api/conversations`, `GET /api/conversations/{id}`, `POST /api/conversations/{id}/messages`
- `POST /api/conversations/{id}/reminder`, `POST /api/conversations/{id}/takeover`, `POST /api/conversations/{id}/release`, `POST /api/conversations/{id}/ops-reply`
- `POST /api/webhooks/tms`: Idempotent receiver for `ndr.created` events.
- `GET /api/ops/eval-report`: Serves `docs/eval_report.json`.
*(Ops routes support optional `Authorization: Bearer <OPS_API_TOKEN>` enforcement when `OPS_API_TOKEN` is set.)*

---

## 9. Security, PII Boundaries & Unit Economics

- **Credential Storage**: Per-shipment/conversation `tms_api_key` values are encrypted at rest with Fernet (`cryptography.fernet`) derived from `SECRET_KEY`, and indexed solely via `hash_api_key()` (SHA-256 prefix). Plaintext keys are never written to `outbox_jobs`, `rate_limit_buckets`, `audit_logs`, or `structlog` output.
- **PII Storage & Masking**: Customer phones are stored only as `customer_phone_masked` (`******3210`) and `customer_phone_hash` (`dlv-ndr-pii:` salted SHA-256). Logs run `_pii_scrubber` to redact sensitive keys, phones, emails, bearer tokens, and `tms_*` keys.
- **Production Hardening**: Swagger/ReDoc docs (`/docs`, `/redoc`) are disabled automatically when `APP_ENV=production`.
- **Unit Economics Model**:
  - `COST_PER_CONTACT_INR = 1.80`, `AVG_RTO_COST_INR = 175.00`, `REATTEMPT_DELIVERY_SUCCESS_RATE = 0.72`.
  - On the 300-case benchmark (`docs/eval_report.json`): `300` contacted shipments (`₹540.00` total contact cost) yielded `183` actionable rescues (`97` reattempts, `55` address updates, `31` prepaid switches) at **`₹2.95` per actionable rescue** (well below the `₹10` target), with `₹23,058.00` estimated avoided RTO cost (`₹22,518.00` estimated net savings).
